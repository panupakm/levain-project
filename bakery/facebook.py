"""Reads the shop's Facebook Page chats, and sends a reply when a person presses Send on the computer running the app.

Kept beside the book, never in it or its copies: the key, the setup place, and one file per chat, so that deleting
a chat's messages removes a whole file, with what was typed or sent. In the book: which customer and orders a chat belongs to, and the cut-off
that keeps deleted messages from being fetched again."""
import hashlib
import http.client
import json
import os
import re
import socket
import ssl
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

from . import db, matching as M
from .db import BKK

API = "https://graph.facebook.com/v27.0"  # the only place the API version is set
EVERY, AFTER_PRESS, KEEP_DAYS, SOON_DAYS, LATEST = 300, 30, 90, 14, 20
LIVE, SEEN = 30, 25  # a chat open on a screen is checked this often, while its page said so this recently (seconds)
WINDOW, LONGEST = 24 * 3600, 2000  # Facebook's limits for a reply: time since the customer wrote, and characters
SLUG = re.compile(r"[0-9a-f]{24}")
NAMELESS = "Facebook user"
KEY_TEXT = r"[\x21-\x7e]{1,2000}"
START = {"started": False, "ready": False, "past": 0, "t": "idle", "none": False, "pubd": False, "ticks": [], "applied": None,
         "test_from": 0, "tests": 0, "picked": None, "page": None, "hide": False, "lan": True, "lang": "en", "tlang": "en",
         "mark": 0, "mark_ids": [], "base": 0, "last_ok": 0, "last_try": 0, "trouble": None, "slow_until": 0, "backoff": 0, "again": None, "restored": None, "auto": None,
         "no_send": False, "faq": None, "added": 0, "checked": None, "cut": False, "gone": None}
# added: when this key was accepted. checked: what Facebook last said about the key itself, {"kind", "at", "ok": when it last accepted it}.
# cut: a connected key was deleted. gone: what to say about the deleted key until OK is pressed.
REFUSED = ("expired", "perm")  # the trouble that only a new key ends: the key was rejected, or may not read messages
REPLY_WAIT = 30  # seconds that deleting the key waits for a reply that is being sent
KEEP = ("hide", "lan", "lang", "tlang", "auto", "faq")  # settings that survive disconnecting


TROUBLE = {"rejected": "expired", "perm": "perm", "offline": "offline"}  # what a failed check is saved as; anything else is "fb"


class Trouble(Exception):
    """kind: offline, fb (not responding), slow, rejected (key), perm (not allowed), person, late, other, empty, unknown (sent or not)"""

    def __init__(self, kind, wait=0, code=0):
        super().__init__(kind)
        self.kind, self.wait, self.code = kind, wait, code


def now():
    return int(db.now().timestamp())


def when(text):
    """Facebook sends 2027-01-01T13:41:00+0000 or a Unix time."""
    if str(text).isdecimal():
        return int(text)
    return int(datetime.strptime(text.replace("Z", "+0000"), "%Y-%m-%dT%H:%M:%S%z").timestamp())


def when_iso(text):
    return int(datetime.fromisoformat(text).timestamp())


def slug(chat_id):
    return hashlib.sha256(chat_id.encode()).hexdigest()[:24]


# ---- talking to Facebook ----

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):  # a redirect could carry the key to another site
        return None


def certificates():
    ctx = ssl.create_default_context()
    if not ctx.cert_store_stats()["x509_ca"] and os.path.exists("/etc/ssl/cert.pem"):
        ctx.load_verify_locations("/etc/ssl/cert.pem")  # Python from python.org on a Mac starts without any
    return ctx


def get(key, path, params):
    """One read. Returns (answer, minutes Facebook asks us to wait). The key travels in a header, never in an address."""
    req = urllib.request.Request(f"{API}/{path}?{urllib.parse.urlencode(params)}", headers={"Authorization": f"Bearer {key}"})
    opener = urllib.request.build_opener(NoRedirect, urllib.request.HTTPSHandler(context=certificates()))
    try:
        with opener.open(req, timeout=20) as r:
            return json.load(r), waiting(r.headers)
    except urllib.error.HTTPError as x:
        try:
            error = json.loads(x.read()).get("error") or {}
        except (ValueError, AttributeError, OSError):
            error = {}
        raise trouble(x.code, error, waiting(x.headers)) from None
    except (ValueError, TimeoutError, socket.timeout):
        raise Trouble("fb") from None
    except urllib.error.URLError as x:
        slow = isinstance(x.reason, (TimeoutError, socket.timeout, ConnectionError))
        raise Trouble("fb" if slow else "offline") from None
    except OSError:
        raise Trouble("fb") from None


def post(key, path, body):
    """One message. Trouble "offline" only when it certainly never left; any other lost connection is "unknown". Never tried twice."""
    host, _, root = API.partition("://")[2].partition("/")
    con = http.client.HTTPSConnection(host, timeout=20, context=certificates())
    try:
        try:
            con.connect()
        except OSError:
            raise Trouble("offline") from None
        try:
            con.request("POST", f"/{root}/{path}", json.dumps(body).encode(), {"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
            r = con.getresponse()
            answer = json.loads(r.read())
        except (OSError, http.client.HTTPException, ValueError):
            raise Trouble("unknown") from None
        if r.status == 200 and isinstance(answer, dict) and answer.get("message_id"):
            return str(answer["message_id"])
        error = answer.get("error") if isinstance(answer, dict) else None
        raise refusal(r.status, error or {}, waiting(r.headers))
    finally:
        con.close()


def refusal(status, error, wait):
    """Why Facebook did not send. Only a clear refusal counts as not sent."""
    code, sub = error.get("code") or 0, error.get("error_subcode") or 0
    if sub == 2018278:
        return Trouble("late", code=code)
    if code in (551, 1545041) or sub in (1545041, 2018001):
        return Trouble("person", code=code)
    x = trouble(status, error, wait)
    return Trouble("unknown", code=code) if x.kind == "fb" else x


def waiting(headers):
    """Minutes until calls are welcome again, when Facebook says so."""
    try:
        use = json.loads(headers.get("X-Business-Use-Case-Usage") or "{}")
        return max([int(u.get("estimated_time_to_regain_access") or 0) for rows in use.values() for u in rows] or [0])
    except (ValueError, TypeError, AttributeError):
        return 0


def trouble(status, error, wait):
    code = error.get("code") or 0
    if status == 429 or code in (4, 17, 32, 613) or 80000 <= code <= 80014:
        return Trouble("slow", wait, code)
    if code in (190, 102, 104) or (status == 401 and not code):
        return Trouble("rejected", code=code)
    if code in (3, 10) or 200 <= code <= 299:
        return Trouble("perm", code=code)
    if status >= 500 or error.get("is_transient") or code in (1, 2) or not code:
        return Trouble("fb", code=code)
    return Trouble("other", code=code)


def online():
    try:
        socket.create_connection(("graph.facebook.com", 443), timeout=5).close()
        return True
    except OSError:
        return False


# ---- files ----

def write(path, text):
    """Whole file or nothing, readable by this user only."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


class KeyStays(Exception):
    """The key file could not be removed, so nothing else was changed."""


class Facebook:
    """Everything except try_key(), tick() and the network reads expects the caller to hold lock."""

    def __init__(self, book, lock):
        self.book, self.lock, self.get, self.post, self.online = book, lock, get, post, online
        self.dir = book.parent / "facebook"
        self.state = {**START, **self._json("state.json", {})}
        if self.state["trouble"] == "expired" and not self.state["checked"]:
            self.state.update(trouble=None, last_try=0)  # older versions called a refused permission the same, so ask again
        self.chats = {}  # slug: chat
        if self.dir.exists():
            for p in self.dir.glob("*.tmp"):
                p.unlink()
            for p in self.dir.glob("chat-*.json"):
                c = self._json(p.name, None)
                if c:
                    self.chats[c["slug"]] = c
                    if (c.get("out") or {}).get("state") == "sending":  # the app stopped before the answer came
                        c["out"].update(state="unknown" if self.has_key() else "left", checks=0)
        self.gen = 0       # changes when the connection changes, so a check already running is thrown away
        self.v = 0         # changes when a page may need to show something new
        self.pending = None  # a key waiting for "is this your Page?"; memory only
        self.people = None   # names offered in steps 4 and 5; memory only
        self.arrived = None
        self.flash = None    # (text, slug to undo) for the next page
        self.want = "check" if self.state["ready"] else None
        self.running, self.last_press, self.brought = None, 0, False  # brought: did the latest check find anything new?
        self.viewing, self.looked = {}, {}  # slug: when a page last said the chat is open, and when it was last checked
        self.undo = {}       # slug: (what was said, order number, {message id: where it was}); memory only
        self.replies_to = True  # ask which message a message answers, until Facebook refuses that
        self.probe, self.told = False, None  # "Check key" was pressed; (what Facebook then said, when). Memory only
        self.posting, self.closing = {}, False  # slug: name, of replies on their way to Facebook; closing: the key is being deleted
        self.key_lock, self.wake, self.stopping = threading.Lock(), threading.Event(), False

    def _json(self, name, default):
        try:
            return json.loads((self.dir / name).read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            return default

    def set(self, **changes):
        self.state.update(changes)
        write(self.dir / "state.json", json.dumps(self.state))
        self.v += 1

    def key(self):
        try:
            return (self.dir / "key.txt").read_text(encoding="utf-8").strip()
        except (OSError, ValueError):
            return ""

    def has_key(self):
        """Looks for the file itself: a key whose details are lost, or that cannot be read, is still there to delete."""
        return os.path.lexists(self.dir / "key.txt")

    def key_state(self):
        """none, on (connected), setup, or orphan: a key file without the details that belong to it."""
        s = self.state
        return "none" if not self.has_key() else "orphan" if not s["page"] else "on" if s["ready"] else "setup" if s["started"] and s["past"] >= 3 else "orphan"

    def checkable(self):
        return bool(re.fullmatch(KEY_TEXT, self.key()))

    def save_chat(self, c, quiet=False):
        write(self.dir / f"chat-{c['slug']}.json", json.dumps(c, ensure_ascii=False))
        self.chats[c["slug"]] = c
        self.v += not quiet

    def drop_chat(self, c):
        self.undo.pop(c["slug"], None)
        (self.dir / f"chat-{c['slug']}.json").unlink(missing_ok=True)
        self.chats.pop(c["slug"], None)
        self.v += 1

    # ---- what the screens ask ----

    def moved(self, con):
        """A book that was connected, on a computer that has no key and never had one."""
        return not self.state["started"] and not self.state["ready"] and not self.chats and not (self.dir / "state.json").exists() and bool(page_row(con))

    def news(self):
        return sum(c["new"] for c in self.chats.values()) if self.state["ready"] else 0

    def busy(self):
        return self.probe or self.want or self.running

    def slow(self):
        return self.state["slow_until"] > now()

    def ask(self, job):
        self.want = job
        self.v += 1
        self.wake.set()

    def check_now(self):
        if not self.busy() and not self.slow() and now() - self.last_press >= AFTER_PRESS:
            self.last_press = now()
            self.ask("test" if not self.state["ready"] else "check")

    def check_key(self):
        """One read that only asks whether Facebook accepts the key."""
        if self.checkable() and not self.slow() and not self.probe:
            self.probe, self.told = True, None
            self.v += 1
            self.wake.set()

    # ---- the key ----

    def heard(self, kind, at=0):
        """What Facebook just said about the key. Only "rejected" means that the key itself is no longer accepted."""
        at, old = at or now(), self.state["checked"] or {}
        return {"kind": kind, "at": at, "ok": at if kind == "ok" else old.get("ok") or self.state["last_ok"]}

    def try_key(self, key):
        """Called without the lock, as it waits for Facebook. Returns (kind, time to try again)."""
        key = "".join(key.split())
        with self.key_lock:
            with self.lock:
                self.pending = None
                was = page_row_of(self.book)
                own = self.state["page"] or was
                if self.slow():
                    return "slow", self.state["slow_until"]
            if not key:
                return "empty", 0
            if not re.fullmatch(KEY_TEXT, key):
                return "rejected", 0
            try:
                page, options = self.whose(key)
            except Trouble as x:
                if x.kind == "slow":
                    with self.lock:
                        self.slow_down(x)
                        return "slow", self.state["slow_until"]
                return {"other": "perm"}.get(x.kind, x.kind), 0
            with self.lock:
                if own and page and page["id"] != own["id"] and (self.state["ready"] or not self.state["started"]):
                    return "other", 0
                if own and not page:
                    page = next((o for o in options if o["id"] == own["id"]), None)
                    if not page:
                        return "other", 0
                self.pending = {"key": key, "page": page, "options": options, "at": now()}
                return "ok", 0

    def whose(self, key):
        """(Page or None, names to choose from). The Page's own entry may be closed to this key, so its chats can name it too."""
        page = None
        try:
            me = self.get(key, "me", {"fields": "id,name"})[0]
            page = {"id": str(me["id"]), "name": me.get("name") or ""}
        except Trouble as x:
            if x.kind not in ("perm", "other"):
                raise
        except KeyError:
            pass
        try:
            rows = self.conversations(key, "me", limit=10, pages=1)
        except Trouble as x:
            if page and x.kind == "other":
                raise Trouble("person") from None
            raise
        sides = [{str(p["id"]): p.get("name") or "" for p in r["people"]} for r in rows if r["people"]]
        both = set.intersection(*map(set, sides)) if sides else set()
        if page:
            if len(both) == 1:
                page["id"] = next(iter(both))  # the id its messages are signed with
            page["name"] = page["name"] or (sides[0].get(page["id"]) if sides else "")
            if page["name"]:
                return page, []
        if len(both) == 1:
            pid = both.pop()
            return {"id": pid, "name": sides[0][pid]}, []
        if not both:
            raise Trouble("nameless")
        return None, [{"id": i, "name": n} for i, n in sides[0].items() if i in both and n]

    def accept(self, con, choice=""):
        """The user said this is the Page."""
        p = self.pending
        if not p or now() - p["at"] > 1800:
            self.pending = None
            raise db.BookError("That took too long, so the key was forgotten. Paste it again.")
        page = p["page"] or next((o for o in p["options"] if o["id"] == choice), None)
        if not page:
            raise db.BookError("Choose which one is your shop's Page.")
        write(self.dir / "key.txt", p["key"])
        self.pending, self.gen, self.probe, self.told = None, self.gen + 1, False, None
        self.state.update(added=now(), checked={"kind": "ok", "at": p["at"], "ok": p["at"]}, cut=False, gone=None)  # saved by set() below
        if self.state["ready"]:
            self.set(trouble=None, again=None, page=page, no_send=False)
            self.ask("check")
        elif page_row(con) and not self.state["started"]:  # a new computer: only the chats are still to be chosen
            self.set(started=True, past=4, page=page, trouble=None)
            self.ask("choices")
        else:
            self.set(started=True, past=3, t="look", none=False, page=page, trouble=None, tests=0)
            self.ask("look")

    def _forget(self, con, **state):
        try:
            (self.dir / "key.txt.tmp").unlink(missing_ok=True)
            (self.dir / "key.txt").unlink(missing_ok=True)  # first, so that a failure leaves everything as it was
        except OSError:
            raise KeyStays from None
        self.gen += 1
        self.want = self.pending = self.people = self.arrived = self.told = None
        self.probe = False
        con.execute("DELETE FROM fb_page")
        self.state = {**START, **{k: self.state[k] for k in KEEP}}
        self.set(**state)

    def hold(self):
        """Before deleting the key. Called without the lock: no new reply starts, and one being sent gets time to end."""
        with self.lock:
            self.closing = True
        end = time.monotonic() + REPLY_WAIT
        while self.posting and time.monotonic() < end:
            time.sleep(0.05)

    def delete_key(self, con, chats=False):
        """The one way to remove a key, whatever state it is in. chats: also delete the chats kept here."""
        kind, heard = self.key_state(), self.state["checked"] or {}
        if kind == "none":
            return
        had, names = bool(self.chats), []
        after = {"started": True, "past": 2, "cut": True} if kind == "on" else {"hide": True}
        self._forget(con, **after)
        for c in self.chats.values():
            if (c.get("out") or {}).get("state") in ("sending", "unknown"):
                names.append(c["name"])
                c["out"]["state"] = "left"  # no key is left to look it up with
                self.save_chat(c)
        if chats and kind == "on":
            con.execute("DELETE FROM fb_chat_order")
            con.execute("UPDATE fb_chat SET customer_id=NULL")
            con.commit()
            for c in list(self.chats.values()):
                self.drop_chat(c)
        self.set(gone={"rejected": heard.get("at", 0) if heard.get("kind") == "rejected" else 0,
                       "chats": "" if not had else "kept" if self.chats else "deleted", "unsure": names})

    def stop(self, con):
        self._forget(con, hide=True)

    # ---- reading ----

    def conversations(self, key, page, since=None, limit=50, pages=10):
        """[{id, t, people}] newest first; with since, only as far back as that time."""
        out, after = [], None
        for _ in range(pages):
            params = {"platform": "messenger", "fields": "id,updated_time,participants", "limit": limit}
            if after:
                params["after"] = after
            data, wait = self.get(key, f"{page}/conversations", params)
            if wait:
                raise Trouble("slow", wait)
            rows = [{"id": str(r["id"]), "t": when(r["updated_time"]), "people": (r.get("participants") or {}).get("data") or []} for r in data.get("data", [])]
            out += rows
            after = ((data.get("paging") or {}).get("cursors") or {}).get("after")
            if not rows or not after or not data["paging"].get("next") or (since is not None and rows[-1]["t"] < since):
                break
        return sorted((r for r in out if since is None or r["t"] >= since), key=lambda r: -r["t"])

    def _messages(self, key, chat_id):
        """Facebook may refuse a field it does not offer this Page, so ask again with less."""
        fields, more = "id,created_time,from,message", ",attachments"
        ask = lambda extra: self.get(key, chat_id, {"fields": f"messages.limit({LATEST}){{{fields}{extra}}}"})
        if self.replies_to:
            try:
                return ask(more + ",reply_to")
            except Trouble as x:
                if x.kind not in ("other", "perm"):
                    raise
            try:
                got = ask(more)
                self.replies_to = False
                return got
            except Trouble as x:
                if x.kind != "other":
                    raise
            return ask("")
        try:
            return ask(more)
        except Trouble as x:
            if x.kind != "other":
                raise
        return ask("")

    def read(self, key, page, conv):
        """The latest messages of one chat, oldest first, and whether there are older ones."""
        data, wait = self._messages(key, conv["id"])
        if wait:
            raise Trouble("slow", wait)
        box, out, name = data.get("messages") or {}, [], ""
        for m in box.get("data", [])[:LATEST]:
            if not m.get("created_time"):
                continue
            who = m.get("from") or {}
            files = (m.get("attachments") or {}).get("data") or []
            kind = "text" if m.get("message") else "photo" if files and all(str(f.get("mime_type", "")).startswith("image/") for f in files) else "other"
            me = str(who.get("id", "")) == page["id"]
            out.append({"id": str(m["id"]), "t": when(m["created_time"]), "me": me, "text": m.get("message") or "", "kind": kind})
            answers = m.get("reply_to") if isinstance(m.get("reply_to"), dict) else {}
            if answers.get("mid") or answers.get("id"):
                out[-1]["re"] = str(answers.get("mid") or answers["id"])
            if not me and who.get("id"):
                conv["person"] = str(who["id"])
            name = name or ("" if me else who.get("name") or "")
        name = next((p["name"] for p in conv["people"] if str(p.get("id")) != page["id"] and p.get("name")), "") or name
        conv["name"] = name or NAMELESS
        return sorted(reversed(out), key=lambda m: m["t"]), bool((box.get("paging") or {}).get("next"))

    # ---- the background worker ----

    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while not self.stopping:
            try:
                self.tick()
            except Exception:
                self.running = None
                print("FACEBOOK CHECK FAILED, will retry:", file=sys.stderr)
                traceback.print_exc()
            self.wake.wait(5)
            self.wake.clear()

    def due(self):
        """The job that is due by the clock."""
        s, old = self.state, now() - self.state["last_try"]
        if self.slow() or not self.key():
            return None
        if s["again"]:
            return s["again"]  # Facebook had asked us to wait
        if s["ready"]:
            return "check" if old >= (3600 if s["trouble"] in REFUSED else EVERY) else None
        return "test" if s["t"] in ("wait", "none") and s["past"] == 3 and old >= EVERY else None

    def tick(self):
        """Look at Facebook if it is time, then delete what is due. In this order, so that a customer who wrote
        while the app was off keeps the chat. Without a connection or internet the deletion goes ahead."""
        try:
            self.look_once()
            self.look_at_open_chat()
        finally:
            with self.lock:
                with_con(self.book, self.expire)

    def look_once(self):
        if self.probe:
            return self.ask_about_key()
        with self.lock:
            job = (None if self.slow() else self.want) or self.due()
            if self.want and self.slow():
                if self.want != "check":
                    self.set(again=self.want)
                self.want = None
            if not job or not self.key():
                self.want = None if not self.key() else self.want
                return
            self.want, self.running, gen, key, page = None, job, self.gen, self.key(), self.state["page"]
            self.set(last_try=now())
        problem = None
        try:
            getattr(self, "_" + job)(gen, key, page)
        except Trouble as x:
            problem = x
        except (KeyError, TypeError, ValueError):  # an answer that is not what Facebook documents
            traceback.print_exc()
            problem = Trouble("fb")
        with self.lock:
            self.running = None
            self.v += 1
            if gen != self.gen:
                return
            if not problem:
                self.set(trouble=None, backoff=0, slow_until=0, last_ok=now(), again=None, checked=self.heard("ok"))
            elif problem.kind == "slow":
                self.slow_down(problem)
                self.set(trouble="slow", again=job if job in ("look", "choices", "bring") else None, checked=self.heard("slow"))
            else:
                self.set(trouble=TROUBLE.get(problem.kind, "fb"), again=None, checked=self.heard(problem.kind if problem.kind in TROUBLE else "fb"))
                if job == "look":
                    self.set(t="idle")

    def ask_about_key(self):
        """"Check key": one read, which brings in no messages. Setup and waiting jobs stay where they are."""
        with self.lock:
            key, page, gen = self.key(), self.state["page"], self.gen
            if not self.probe or self.slow() or not key:
                self.probe = False
                return
        kind, problem = "ok", None
        try:
            _, wait = self.get(key, f"{(page or {}).get('id') or 'me'}/conversations", {"platform": "messenger", "fields": "id", "limit": 1})
            if wait:
                problem = Trouble("slow", wait)
        except Trouble as x:
            problem = x
        if problem:
            kind = problem.kind if problem.kind in (*TROUBLE, "slow") else "fb"
        with self.lock:
            if gen != self.gen:
                return
            self.probe, self.told = False, (kind, now())
            self.v += 1
            if self.key_state() == "orphan":  # write nothing beside it: the details it needs are missing
                self.state["checked"] = self.heard(kind)
                if problem and kind == "slow":
                    self.state["slow_until"] = now() + max(problem.wait, 10) * 60
                return
            if kind == "slow":
                self.slow_down(problem)
            was = self.state["trouble"]
            self.set(checked=self.heard(kind), trouble=None if kind == "ok" else TROUBLE.get(kind, kind))
            if kind == "ok" and was and self.state["ready"]:
                self.ask("check")  # messages may have waited

    def look_at_open_chat(self):
        """One chat: a reply that may or may not have been sent comes first, then the chats open on a screen."""
        with self.lock:
            s, at = self.state, now()
            if not s["ready"] or self.slow() or s["trouble"] in REFUSED or not self.key():
                return
            self.viewing = {k: t for k, t in self.viewing.items() if at - t < SEEN and k in self.chats}
            unsure = [k for k, c in self.chats.items() if (c.get("out") or {}).get("state") == "unknown" and at - self.looked.get(k, 0) >= 10]
            todo = unsure or [k for k in self.viewing if at - self.looked.get(k, 0) >= LIVE]
            if not todo:
                return
            one = min(todo, key=lambda k: self.looked.get(k, 0))
            self.looked[one] = at
            gen, key, page, conv = self.gen, self.key(), s["page"], {"id": self.chats[one]["id"], "people": []}
        try:
            msgs, older = self.read(key, page, conv)
        except Trouble as x:
            with self.lock:
                if self._mine(gen) and x.kind == "slow":
                    self.slow_down(x)
                    self.set(trouble="slow", checked=self.heard("slow"))
                elif self._mine(gen) and x.kind == "rejected":
                    self.set(trouble="expired", checked=self.heard("rejected"))
            return
        with self.lock:
            if not self._mine(gen):
                return
            with_con(self.book, lambda con: self.store(con, conv, msgs, older))
            c = self.chats.get(one)
            out = c and c.get("out")
            if out and out["state"] == "unknown" and out["at"] <= at:
                out["checks"] = out.get("checks", 0) + 1
                if out["checks"] >= 2 and at - out["at"] >= 20:
                    out["state"] = "lost"
                self.save_chat(c)

    def slow_down(self, x):
        wait = max(x.wait, min(60, self.state["backoff"] * 2 or 10))
        self.set(backoff=min(60, wait), slow_until=now() + wait * 60)

    def _mine(self, gen):
        """Runs under the lock: has the connection changed since this check began?"""
        return gen == self.gen

    def _check(self, gen, key, page):
        s = self.state
        mark, known = s["mark"], s["mark_ids"]
        rows = [r for r in self.conversations(key, page["id"], since=mark) if r["t"] > mark or r["id"] not in known]
        self.brought = False
        for conv in reversed(rows):  # oldest first, so a check that stops halfway goes on from there
            try:
                msgs, older = self.read(key, page, conv)
            except Trouble as x:
                if x.kind not in ("perm", "other"):
                    raise
                print(f"Facebook would not show one chat (code {x.code}); the others go on.", file=sys.stderr)
                msgs = None
            with self.lock:
                if not self._mine(gen):
                    return
                if msgs:
                    with_con(self.book, lambda con: self.store(con, conv, msgs, older))
                s = self.state
                self.set(mark=conv["t"], mark_ids=(s["mark_ids"] if s["mark"] == conv["t"] else []) + [conv["id"]])

    def _look(self, gen, key, page):
        """Step 4: customers' chats that can be read already."""
        found = []
        for conv in self.conversations(key, page["id"], limit=10, pages=1):
            msgs, _ = self.read(key, page, conv)
            if any(not m["me"] and m["text"] for m in msgs):
                found.append({"id": slug(conv["id"]), "name": conv["name"], "t": conv["t"]})
            if len(found) == 5:
                break
        with self.lock:
            if self._mine(gen):
                self.people = found
                self.set(t="found" if found else "idle", none=not found)

    def _test(self, gen, key, page):
        since = self.state["test_from"]
        hit = None
        for conv in self.conversations(key, page["id"], since=since):
            msgs, _ = self.read(key, page, conv)
            hit = next(({"name": conv["name"], "t": m["t"], "text": m["text"]} for m in reversed(msgs) if not m["me"] and m["text"] and m["t"] >= since), None)
            if hit:
                break
        with self.lock:
            if self._mine(gen) and self.state["t"] in ("wait", "none"):
                self.arrived = hit
                tests = self.state["tests"] + 1
                self.set(tests=tests, t="arrived" if hit else "none" if tests >= 2 or self.state["t"] == "none" or self.last_press > since else "wait")

    def _choices(self, gen, key, page):
        rows = self.conversations(key, page["id"], pages=2)
        for conv in rows:
            conv["name"] = next((p["name"] for p in conv["people"] if str(p.get("id")) != page["id"] and p.get("name")), "")
            if not conv["name"]:
                self.read(key, page, conv)
        with self.lock:
            if self._mine(gen):
                cut = with_con(self.book, cutoffs)
                self.people = [{"id": slug(c["id"]), "name": c["name"], "t": c["t"], "conv": c} for c in rows if c["t"] > cut.get(c["id"], (0,))[0]]
                top = rows[0]["t"] if rows else now()
                self.set(mark=top, mark_ids=[c["id"] for c in rows if c["t"] == top], base=top)

    def _bring(self, gen, key, page):
        """Step 5: fetch the chosen chats, then open the inbox."""
        if self.people is None:
            self._choices(gen, key, page)
        picked = [p["conv"] for p in self.people or [] if p["id"] in (self.state["picked"] or [])]
        for conv in picked:
            msgs, older = self.read(key, page, conv)
            with self.lock:
                if not self._mine(gen):
                    return
                with_con(self.book, lambda con: self.store(con, conv, msgs, older, chosen=True))
        with self.lock:
            if self._mine(gen):
                with_con(self.book, lambda con: save_page(con, page))
                self.people = None
                self.set(ready=True, started=False, past=5, hide=True, picked=None, t="idle")

    # ---- chats ----

    def store(self, con, conv, msgs, older, chosen=False):
        """Adds fetched messages to a chat. Whatever was deleted stays deleted, even if this check began before."""
        cut_t, cut_ids = cutoffs(con).get(conv["id"], (0, []))
        msgs = [m for m in msgs if m["t"] >= cut_t and m["id"] not in cut_ids]
        c = self.chats.get(slug(conv["id"]))
        tidied = c and self._recognise(c, conv, msgs)
        have = {m["id"] for m in c["msgs"]} if c else set()
        fresh = [m for m in msgs if m["id"] not in have]
        theirs = [m for m in fresh if not m["me"]]
        if not c:
            # A chat that was not chosen, or was deleted, comes back only when that person writes.
            if not theirs or not (chosen or cut_t or any(m["t"] > self.state["base"] for m in theirs)):
                return
            c = {"slug": slug(conv["id"]), "id": conv["id"], "name": conv["name"], "todo": True, "done_at": None, "new": False, "older": older and not cut_t, "msgs": []}
        elif fresh and len(fresh) == len(msgs) and older and not cut_t:
            c["older"] = True  # more was written than the app could read
        if not fresh:
            return self.save_chat(c, quiet=tidied == "quiet") if tidied else None
        answers = {M.plain(a) for a in (self.state["faq"] or {}).get("answers", [])}
        for m in fresh:
            if m["me"] and M.plain(m["text"]) in answers:
                m["auto"] = True
        if theirs and (not c["msgs"] or theirs[-1]["t"] >= c["msgs"][-1]["t"]):
            c.update(todo=True, done_at=None, new=not max((m for m in fresh if not m.get("auto")), key=lambda m: m["t"])["me"])  # the shop may have answered already
        if conv["name"] != NAMELESS:
            c["name"] = conv["name"]
        c["msgs"] = sorted(c["msgs"] + fresh, key=lambda m: m["t"])
        M.match(c["msgs"], {m["id"] for m in fresh}, {o["token"]: o["id"] for o in M.of_chat(con, conv["id"]) if M.is_open(o)})
        if conv.get("person"):
            c["person"] = conv["person"]
        out = c.get("out") or {}
        if (theirs and out.get("state") in ("other", "late", "person")
                or out.get("state") in ("other", "late") and any(m["me"] and M.plain(m["text"]) == M.plain(out["text"]) for m in fresh)):
            c["out"] = None  # they wrote again, or the same text was sent in Messenger: the old refusal says nothing now
        self.brought = True
        self.save_chat(c)

    def _recognise(self, c, conv, msgs):
        """What was sent from here comes back from Facebook, perhaps under another id. Returns what changed."""
        changed, have = "", {m["id"]: m for m in c["msgs"]}
        if conv.get("person") and c.get("person") != conv["person"]:
            c["person"], changed = conv["person"], "quiet"
        for m in msgs:
            mine = have.get(m["id"])
            if not m["me"] or (mine and not mine.get("local")):
                continue
            mine = mine or next((x for x in c["msgs"] if x.get("local") and M.plain(x["text"]) == M.plain(m["text"]) and abs(x["t"] - m["t"]) <= 300), None)
            if mine:
                mine.update(id=m["id"], t=m["t"])
                del mine["local"]
                have[m["id"]], changed = mine, changed or "quiet"
            elif (c.get("out") or {}).get("state") in ("sending", "unknown", "lost", "left") and M.plain(c["out"]["text"]) == M.plain(m["text"]) and m["t"] >= c["out"]["at"] - 120:
                m["sent"], changed = True, "seen"
                self._was_sent(c, c["out"]["token"], m["t"])
        return changed

    def _was_sent(self, c, token, t):
        c.update(last={"token": token, "at": t}, out=None, draft="")

    # ---- replying ----

    def reply_by(self, c):
        """When Facebook stops taking a reply, or 0 when the customer has written nothing."""
        return max((m["t"] + WINDOW for m in c["msgs"] if not m["me"]), default=0)

    def keep_draft(self, c, text):
        if (c.get("out") or {}).get("state") not in ("sending", "unknown") and c.get("draft", "") != text[:20000]:
            c["draft"] = text[:20000]
            self.save_chat(c, quiet=True)

    def edited(self, c, text):
        """A message Facebook refused can be sent again once its text is different."""
        if (c.get("out") or {}).get("state") == "other" and text.strip() != c["out"]["text"]:
            c["out"] = None
            self.save_chat(c, quiet=True)

    def send(self, key_, text, token):
        """One press of Send. Called without the lock, as it waits for Facebook. Returns what happened; "ok" only when Facebook took it."""
        while self.closing:  # first see whether the key is still there
            time.sleep(0.05)
        with self.lock:
            c = self.chats.get(key_)
            if not c:
                return "gone"
            if (c.get("last") or {}).get("token") == token:
                return "ok"  # the button was pressed twice
            if (c.get("out") or {}).get("state") in ("sending", "unknown"):
                return c["out"]["state"]
            if not text.strip():
                return "empty"
            c["draft"] = text
            s = self.state
            early = ("meta" if s["no_send"] else "late" if now() >= self.reply_by(c) else "long" if len(text.strip()) > LONGEST
                     else "perm" if s["ready"] and s["trouble"] == "perm" else "off" if not s["ready"] or not self.key() else "key" if s["trouble"] == "expired" else "slow" if self.slow() else "")
            c["out"] = {"state": early or "sending", "token": token, "text": text.strip(), "at": now(), "checks": 0, "until": s["slow_until"]}
            self.save_chat(c)  # on disk first, so that a stop in the middle is never taken for "not sent"
            if early:
                return early
            gen, key, page, conv, person = self.gen, self.key(), s["page"], {"id": c["id"], "people": []}, c.get("person")
            mine = c["out"]
            self.posting[key_] = c["name"]
        try:
            return self._post_reply(key_, text, token, gen, key, page, conv, person, mine)
        finally:
            self.posting.pop(key_, None)

    def _post_reply(self, key_, text, token, gen, key, page, conv, person, mine):
        mid, problem = None, None
        try:
            if not person:  # a chat kept since before the app could reply
                try:
                    self.read(key, page, conv)
                except Trouble as x:
                    raise Trouble("offline" if x.kind in ("offline", "fb") else x.kind, x.wait, x.code) from None  # nothing was sent yet
                person = conv.get("person")
                if not person:
                    raise Trouble("person")
            mid = self.post(key, f"{page['id']}/messages", {"recipient": {"id": person}, "messaging_type": "RESPONSE", "message": {"text": text.strip()}})
        except Trouble as x:
            problem = x
        except Exception:
            traceback.print_exc()
            problem = Trouble("unknown")
        with self.lock:
            c = self.chats.get(key_)
            if not c:
                return "gone"
            if (c.get("last") or {}).get("token") == token:
                return "ok"  # a check saw it in the chat before the answer came
            if c.get("out") is not mine:
                return "gone"
            if mid:
                if mid not in [m["id"] for m in c["msgs"]]:
                    c["msgs"].append({"id": mid, "t": max(now(), c["msgs"][-1]["t"]), "me": True, "text": text.strip(), "kind": "text", "sent": True, "local": True})
                    M.match(c["msgs"], {mid}, {})
                self._was_sent(c, token, now())
                c["new"] = False
                self.save_chat(c)
                return "ok"
            kind = {"offline": "net", "perm": "meta", "rejected": "key", "person": "person", "slow": "slow", "late": "late", "other": "other"}.get(problem.kind, "unknown")
            if kind == "unknown" and not self.has_key():
                kind = "left"  # the key was deleted meanwhile
            if self._mine(gen):
                if kind == "meta":
                    self.set(no_send=True)
                elif kind == "key":
                    self.set(trouble="expired", checked=self.heard("rejected"))
                elif kind == "slow":
                    self.slow_down(problem)
            if problem.code:
                print(f"Facebook did not send a reply (code {problem.code}).", file=sys.stderr)
            c["out"].update(state=kind, **({"until": self.state["slow_until"]} if kind == "slow" else {}))
            self.looked.pop(key_, None)
            self.save_chat(c)
            self.wake.set()
            return kind

    def move(self, c, ids, to, said, number=None):
        """A person's choice. Later checks only place new messages, so it stays."""
        self.undo[c["slug"]] = (said, number, {m["id"]: m.get("to") for m in c["msgs"] if m["id"] in ids})
        for m in c["msgs"]:
            if m["id"] in ids:
                m["to"] = to
        self.save_chat(c)

    def move_back(self, c):
        _, _, was = self.undo.pop(c["slug"], (None, None, {}))
        for m in c["msgs"]:
            if m["id"] in was:
                m["to"] = was[m["id"]]
        self.save_chat(c)

    def mark_done(self, c, done):
        c.update(todo=not done, done_at=now() if done else None, new=False)
        self.save_chat(c)

    def delete(self, con, c, upto=None, auto=False):
        """Deletes the messages up to one of them (all when not given). The cut-off is saved in the book first."""
        msgs = c["msgs"]
        end = next((i for i, m in enumerate(msgs) if m["id"] == upto), len(msgs) - 1)
        if all(m["me"] for m in msgs[end + 1:]):  # nothing new from the customer, so nothing is worth keeping
            end = len(msgs) - 1
        t = msgs[end]["t"]
        set_cutoff(con, c["id"], t, [m["id"] for m in msgs[:end + 1] if m["t"] == t or m.get("local")], db.now().date().isoformat(), auto)
        con.commit()
        self._keep(c, msgs[end + 1:])

    def _keep(self, c, msgs):
        if msgs:
            c.update(msgs=msgs, older=False, draft="", out=None, last=None)
            self.undo.pop(c["slug"], None)
            self.save_chat(c)
        else:
            self.drop_chat(c)

    def expire(self, con):
        """Deletes chats marked done long enough ago. Needs no internet and no connection."""
        today = db.now().date()
        for c in list(self.chats.values()):
            if not c["todo"] and c["done_at"] and today >= due(c):
                self.delete(con, c, auto=True)
                old = self.state["auto"]
                self.set(auto=[old[0] + 1 if old and old[1] == str(today) else 1, str(today)])

    def tidy(self, con):
        """At the start and after a restore: finish any deletion that was cut short."""
        if self.state["page"] and not self.has_key():  # the key went, and the app stopped before it could note that
            self._forget(con, **({"started": True, "past": 2, "cut": True} if self.state["ready"] else {"hide": True}))
            con.commit()
        cut = cutoffs(con)
        for c in list(self.chats.values()):
            t, ids = cut.get(c["id"], (0, []))
            left = [m for m in c["msgs"] if m["t"] >= t and m["id"] not in ids]
            if len(left) < len(c["msgs"]):
                self._keep(c, left)
            if left and not any("to" in m for m in left):
                M.adopt(c, M.of_chat(con, c["id"]))
                if any("to" in m for m in left):
                    self.save_chat(c)


    # ---- restoring a copy of the book ----

    def before_restore(self, con):
        return [tuple(r) for r in con.execute("SELECT chat_id, cut_t, cut_ids, cut_on, cut_auto FROM fb_chat WHERE cut_t IS NOT NULL")]

    def after_restore(self, cuts, name):
        """Deleted messages stay deleted, and the connection carries on: neither depends on the copy."""
        known = (self.dir / "state.json").exists()

        def put_back(con):
            for chat_id, t, ids, day_, auto in cuts:
                set_cutoff(con, chat_id, t, json.loads(ids), day_, auto)
            if known:
                con.execute("DELETE FROM fb_page")
            if self.state["ready"]:
                save_page(con, self.state["page"])
            con.commit()
            self.tidy(con)
        with_con(self.book, put_back)
        if self.state["ready"]:
            self.set(restored=(re.findall(r"\d{4}-\d\d-\d\d", name) or [""])[-1])


def due(c):
    """The Bangkok date on which a chat marked done is deleted."""
    return local(c["done_at"]).date() + timedelta(days=KEEP_DAYS)


# ---- in the book ----

def with_con(book, work):
    con = db.connect(book)
    try:
        out = work(con)
        con.commit()
        return out
    finally:
        con.close()


def page_row(con):
    r = con.execute("SELECT * FROM fb_page").fetchone()
    return {"id": r["page_id"], "name": r["name"]} if r else None


def page_row_of(book):
    return with_con(book, page_row)


def save_page(con, page):
    con.execute("INSERT OR REPLACE INTO fb_page (id, page_id, name) VALUES (1,?,?)", (page["id"], page["name"]))


def cutoffs(con):
    return {r["chat_id"]: (r["cut_t"], json.loads(r["cut_ids"])) for r in con.execute("SELECT * FROM fb_chat WHERE cut_t IS NOT NULL")}


def set_cutoff(con, chat_id, t, ids, day, auto):
    """The later cut-off wins."""
    old = con.execute("SELECT * FROM fb_chat WHERE chat_id=?", (chat_id,)).fetchone()
    if old and old["cut_t"] is not None:
        if old["cut_t"] > t:
            return
        if old["cut_t"] == t:
            ids = sorted({*ids, *json.loads(old["cut_ids"])})
    con.execute("INSERT OR IGNORE INTO fb_chat (chat_id) VALUES (?)", (chat_id,))
    con.execute("UPDATE fb_chat SET cut_t=?, cut_ids=?, cut_on=?, cut_auto=? WHERE chat_id=?", (t, json.dumps(ids), day, int(auto), chat_id))


def link(con, chat_id):
    return con.execute("SELECT * FROM fb_chat WHERE chat_id=?", (chat_id,)).fetchone()


def set_link(con, chat_id, customer_id):
    """Orders already saved stay with the customer they were saved for, and then no longer count as this chat's."""
    con.execute("INSERT OR IGNORE INTO fb_chat (chat_id) VALUES (?)", (chat_id,))
    con.execute("UPDATE fb_chat SET customer_id=? WHERE chat_id=?", (customer_id, chat_id))


def add_order(con, chat_id, order_id):
    con.execute("INSERT OR IGNORE INTO fb_chat_order (chat_id, order_id) VALUES (?,?)", (chat_id, order_id))


# ---- dates as people read them ----

def local(t):
    return datetime.fromtimestamp(t, BKK)


def clock(t):
    return f"{local(t):%H:%M}"


def day(t):
    d, today = local(t), db.now()
    return f"{d:%a} {d.day} {d:%b}" + ("" if d.year == today.year or today - d < timedelta(days=60) else f" {d.year}")


def stamp(t, full=False):
    """20:41 today, otherwise the day; full adds the time to the day."""
    return clock(t) if local(t).date() == db.now().date() else day(t) + (f", {clock(t)}" if full else "")
