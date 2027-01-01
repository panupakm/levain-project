"""Reads the shop's Facebook Page chats. It never sends anything to Facebook or to customers.

Kept beside the book, never in it or its copies: the key, the setup place, and one file per chat, so that deleting
a chat's messages removes a whole file. In the book: which customer and order a chat belongs to, and the cut-off
that keeps deleted messages from being fetched again."""
import hashlib
import json
import os
import re
import socket
import ssl
import sys
import threading
import traceback
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

from . import db
from .db import BKK

API = "https://graph.facebook.com/v27.0"  # the only place the API version is set
EVERY, AFTER_PRESS, KEEP_DAYS, SOON_DAYS, LATEST = 300, 30, 90, 14, 20
SLUG = re.compile(r"[0-9a-f]{24}")
NAMELESS = "Facebook user"
START = {"started": False, "ready": False, "past": 0, "t": "idle", "none": False, "pubd": False, "ticks": [], "applied": None,
         "test_from": 0, "tests": 0, "picked": None, "page": None, "hide": False, "lan": True, "lang": "en", "tlang": "en",
         "mark": 0, "mark_ids": [], "base": 0, "last_ok": 0, "last_try": 0, "trouble": None, "slow_until": 0, "backoff": 0, "again": None, "restored": None, "auto": None}
KEEP = ("hide", "lan", "lang", "tlang", "auto")  # settings that survive disconnecting


class Trouble(Exception):
    """kind: offline, fb (not responding), slow, rejected (key), perm (not allowed), person, other, empty"""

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


class Facebook:
    """Everything except try_key(), tick() and the network reads expects the caller to hold lock."""

    def __init__(self, book, lock):
        self.book, self.lock, self.get, self.online = book, lock, get, online
        self.dir = book.parent / "facebook"
        self.state = {**START, **self._json("state.json", {})}
        self.chats = {}  # slug: chat
        if self.dir.exists():
            for p in self.dir.glob("*.tmp"):
                p.unlink()
            for p in self.dir.glob("chat-*.json"):
                c = self._json(p.name, None)
                if c:
                    self.chats[c["slug"]] = c
        self.gen = 0       # changes when the connection changes, so a check already running is thrown away
        self.v = 0         # changes when a page may need to show something new
        self.pending = None  # a key waiting for "is this your Page?"; memory only
        self.people = None   # names offered in steps 4 and 5; memory only
        self.arrived = None
        self.flash = None    # (text, slug to undo) for the next page
        self.want = "check" if self.state["ready"] else None
        self.running, self.last_press, self.brought = None, 0, False  # brought: did the latest check find anything new?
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
        except FileNotFoundError:
            return ""

    def save_chat(self, c):
        write(self.dir / f"chat-{c['slug']}.json", json.dumps(c, ensure_ascii=False))
        self.chats[c["slug"]] = c
        self.v += 1

    def drop_chat(self, c):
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
        return self.want or self.running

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

    # ---- the key ----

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
            if not re.fullmatch(r"[\x21-\x7e]{1,2000}", key):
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
        self.pending, self.gen = None, self.gen + 1
        if self.state["ready"]:
            self.set(trouble=None, again=None, page=page)
            self.ask("check")
        elif page_row(con) and not self.state["started"]:  # a new computer: only the chats are still to be chosen
            self.set(started=True, past=4, page=page, trouble=None)
            self.ask("choices")
        else:
            self.set(started=True, past=3, t="look", none=False, page=page, trouble=None, tests=0)
            self.ask("look")

    def _forget(self, con, **state):
        self.gen += 1
        self.want = self.pending = self.people = self.arrived = None
        (self.dir / "key.txt").unlink(missing_ok=True)
        con.execute("DELETE FROM fb_page")
        self.state = {**START, **{k: self.state[k] for k in KEEP}}
        self.set(**state)

    def disconnect(self, con, delete):
        if delete:
            con.execute("UPDATE fb_chat SET customer_id=NULL, order_id=NULL")
            con.commit()
            for c in list(self.chats.values()):
                self.drop_chat(c)
        self._forget(con, started=True, past=2)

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

    def read(self, key, page, conv):
        """The latest messages of one chat, oldest first, and whether there are older ones."""
        fields = "id,created_time,from,message"
        try:
            data, wait = self.get(key, conv["id"], {"fields": f"messages.limit({LATEST}){{{fields},attachments}}"})
        except Trouble as x:
            if x.kind != "other":
                raise
            data, wait = self.get(key, conv["id"], {"fields": f"messages.limit({LATEST}){{{fields}}}"})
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
            return "check" if old >= (3600 if s["trouble"] == "expired" else EVERY) else None
        return "test" if s["t"] in ("wait", "none") and s["past"] == 3 and old >= EVERY else None

    def tick(self):
        """Look at Facebook if it is time, then delete what is due. In this order, so that a customer who wrote
        while the app was off keeps the chat. Without a connection or internet the deletion goes ahead."""
        try:
            self.look_once()
        finally:
            with self.lock:
                with_con(self.book, self.expire)

    def look_once(self):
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
                self.set(trouble=None, backoff=0, slow_until=0, last_ok=now(), again=None)
            elif problem.kind == "slow":
                self.slow_down(problem)
                self.set(trouble="slow", again=job if job in ("look", "choices", "bring") else None)
            else:
                self.set(trouble={"rejected": "expired", "perm": "expired", "offline": "offline"}.get(problem.kind, "fb"), again=None)
                if job == "look":
                    self.set(t="idle")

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
        msgs = [m for m in msgs if m["t"] > cut_t or (m["t"] == cut_t and m["id"] not in cut_ids)]
        c = self.chats.get(slug(conv["id"]))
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
            return
        if theirs and (not c["msgs"] or theirs[-1]["t"] >= c["msgs"][-1]["t"]):
            c.update(todo=True, done_at=None, new=not max(fresh, key=lambda m: m["t"])["me"])  # the shop may have answered already
        if conv["name"] != NAMELESS:
            c["name"] = conv["name"]
        c["msgs"] = sorted(c["msgs"] + fresh, key=lambda m: m["t"])
        self.brought = True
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
        set_cutoff(con, c["id"], t, [m["id"] for m in msgs[:end + 1] if m["t"] == t], db.now().date().isoformat(), auto)
        con.commit()
        self._keep(c, msgs[end + 1:])

    def _keep(self, c, msgs):
        if msgs:
            c.update(msgs=msgs, older=False)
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
        cut = cutoffs(con)
        for c in list(self.chats.values()):
            t, ids = cut.get(c["id"], (0, []))
            left = [m for m in c["msgs"] if m["t"] > t or (m["t"] == t and m["id"] not in ids)]
            if len(left) < len(c["msgs"]):
                self._keep(c, left)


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
    """Orders already saved stay with the customer they were saved for."""
    con.execute("INSERT OR IGNORE INTO fb_chat (chat_id) VALUES (?)", (chat_id,))
    con.execute("UPDATE fb_chat SET order_id=CASE WHEN customer_id=? THEN order_id END, customer_id=? WHERE chat_id=?", (customer_id, customer_id, chat_id))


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
