"""Who may open the copy on his computer (L1 to L10) and the phone PIN (P1 to P18). Not used on a private server.

Two ways in, and nothing else:
- the main port, for a browser signed in with the one-time link that Levain makes at start or after Return in its window;
- the private port, for a phone unlocked with the PIN. Only Tailscale Serve should point there.
An IP address, a Host or a forwarding header never opens anything."""
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from urllib.parse import urlsplit

from . import db
from .db import BookError
from .facebook import write

OPEN_HOURS = 12  # a phone locks this long after the PIN was entered (his choice). Lock, a restart and a new PIN lock it sooner
LINK_FOR = 600  # seconds a sign-in link works
TRIES, FIRST_WAIT, NEXT_WAIT = 5, 15 * 60, 3600
MOST = 20  # browsers and phones remembered at a time; the oldest goes first
STAY = 400 * 86400  # seconds a signed-in browser stays signed in: the longest that browsers allow
RUNS = "01234567890 09876543210"


def digest(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def slow_hash(pin, salt, how):
    if how == "scrypt":
        return hashlib.scrypt(pin.encode(), salt=salt, n=2 ** 15, r=8, p=1, maxmem=2 ** 26).hex()
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, 600_000).hex()  # the Python that comes with macOS may have no scrypt


def private_address(text):
    """"https://name:8443" as browsers send it, or ValueError."""
    u = urlsplit(text.strip().rstrip("/").lower())
    if u.scheme != "https" or not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", u.hostname or "") or re.fullmatch(r"[\d.]+", u.hostname) or u.path or u.query or u.fragment or u.username is not None:
        raise ValueError("write it like https://name.example.ts.net:8443")
    return f"https://{u.hostname}" + (f":{u.port}" if u.port not in (None, 443) else "")


class Access:
    def __init__(self, book, address=None, clock=time.time, updated=False):
        """updated: the book was there before this file, so he is told once what changed."""
        self.path, self.address, self.clock = book.parent / "access" / "access.json", address, clock
        self.name = "[::1]"  # the one host name on the main port; app.py falls back to 127.0.0.1 where there is no IPv6
        self.lock, self.trying = threading.RLock(), threading.Lock()
        self.link = None  # (digest, until)
        self.phones = {}  # digest: when the PIN was entered. In memory only, so a restart locks every phone
        self.seen = None  # when the private address was last opened, in this run
        try:
            s = json.loads(self.path.read_text(encoding="utf-8"))
            self.s = s if isinstance(s, dict) and re.fullmatch("[0-9a-f]{8}", str(s.get("id"))) else None
        except (OSError, ValueError):
            self.s = None
        fresh = {"id": secrets.token_hex(4), "browsers": {}, "pin": None, "wrong": 0, "until": 0, "notice": updated, "step": 1}
        self.s = {**fresh, **(self.s or {})}
        self.save()

    def save(self):
        write(self.path, json.dumps(self.s))

    def set(self, **k):
        with self.lock:
            self.s.update(k)
            self.save()

    # ---- the computer ----

    @property
    def cookie(self):
        return f"levain-{self.s['id']}"  # every copy has its own name, so two copies do not sign each other out

    def new_link(self, port):
        """Only the window Levain runs in may call this. An unused link stops working."""
        token = secrets.token_urlsafe(32)
        with self.lock:
            self.link = digest(token), self.clock() + LINK_FOR
        return f"http://{self.name}:{port}/in/{token}"

    def signed_in(self, token):
        return bool(token) and digest(token) in self.s["browsers"]

    def sign_in(self, token, now=None):
        """The link's token, and the browser's present one. Returns a new cookie value, "" if it already had one, None if refused."""
        with self.lock:
            good = self.link and self.clock() < self.link[1] and hmac.compare_digest(self.link[0], digest(token))
            if good:
                self.link = None
            if self.signed_in(now):
                return ""
            if not good:
                return None
            new = secrets.token_urlsafe(32)
            kept = sorted(self.s["browsers"].items(), key=lambda x: x[1])[-(MOST - 1):]
            self.set(browsers={**dict(kept), digest(new): int(self.clock())})
            return new

    # ---- the PIN ----

    @property
    def has_pin(self):
        p = self.s["pin"]
        return bool(p) and (p["how"] != "scrypt" or hasattr(hashlib, "scrypt"))

    def set_pin(self, one, two):
        if not re.fullmatch("[0-9]{6}", one):
            raise BookError("Enter all 6 digits.")
        if len(set(one)) == 1 or one in RUNS:
            raise BookError("Too easy to guess. Choose another.")
        if one != two:
            raise BookError("The two PINs are different. Type it again.")
        salt, how = secrets.token_bytes(16), "scrypt" if hasattr(hashlib, "scrypt") else "pbkdf2"
        pin = {"how": how, "salt": salt.hex(), "hash": slow_hash(one, salt, how)}
        with self.trying, self.lock:
            self.phones.clear()
            self.set(pin=pin, wrong=0, until=0, notice=False)

    def wait(self):
        """Until when unlocking is stopped, or 0. A clock that was moved back cannot make the wait longer than an hour."""
        until, now = self.s["until"], self.clock()
        return until if now < until <= now + NEXT_WAIT else 0

    def try_pin(self, pin):
        """Returns (cookie value or None, what went wrong)."""
        with self.trying:  # one at a time, so many tries at once do not get more than five
            if not self.has_pin:
                return None, {"pin": False}
            if self.wait():
                return None, {"until": self.clock_text()}
            if not re.fullmatch("[0-9]{6}", pin):
                return None, {"err": "Enter all 6 digits."}
            p = self.s["pin"]
            if hmac.compare_digest(slow_hash(pin, bytes.fromhex(p["salt"]), p["how"]), p["hash"]):
                token = secrets.token_urlsafe(32)
                with self.lock:
                    self.phones = {k: v for k, v in list(self.phones.items())[-(MOST - 1):] if self.left(v)}
                    self.phones[digest(token)] = self.clock()
                    if self.s["wrong"]:
                        self.set(wrong=0, until=0)
                return token, {}
            wrong = self.s["wrong"] + 1
            if wrong % TRIES:
                self.set(wrong=wrong)
                left = TRIES - wrong % TRIES
                return None, {"err": f"Wrong PIN. {left} {'try' if left == 1 else 'tries'} left."}
            self.set(wrong=wrong, until=self.clock() + (FIRST_WAIT if wrong == TRIES else NEXT_WAIT))
            return None, {"until": self.clock_text()}

    def clock_text(self):
        until = self.wait()
        return f"{db.now().fromtimestamp(until, db.now().tzinfo):%H:%M}" if until else ""

    # ---- phones ----

    @property
    def phone_cookie(self):
        return f"__Host-levain-{self.s['id']}"

    def left(self, since):
        """Seconds until a phone locks by itself, or 0. By the clock on the wall, so time asleep counts; a clock moved back does not add any."""
        gone = self.clock() - since
        return max(0, OPEN_HOURS * 3600 - gone) if gone >= 0 else 0

    def unlocked(self, token):
        """Seconds left, or 0 when locked."""
        with self.lock:
            since = self.phones.get(digest(token or ""))
            return 0 if since is None else self.left(since)

    def lock_phone(self, token):
        with self.lock:
            self.phones.pop(digest(token or ""), None)

    def opened(self):
        """A page was asked for at the private address, so it works."""
        self.seen = self.clock()
