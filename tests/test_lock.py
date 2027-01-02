"""The lock on his computer's copy and the phone PIN (L1 to L10, P1 to P18). Every PIN, address and name is made up."""
import http.client
import json
import os
import re
import select
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
import urllib.parse
from datetime import datetime
from pathlib import Path

from bakery import access, db
from bakery.access import Access, private_address
from bakery.backup import Backups
from bakery.web import App, make_server
from tests import test_messenger

ROOT = Path(__file__).resolve().parent.parent
PIN, OTHER = "482915", "135790"
NAME = "mac.example.ts.net:8443"
SECRET = "Mali Example"


class Lock(test_messenger.Messenger):
    """Over real connections, with both ports open and a chat, an order and a customer that must not show."""
    for _n in [n for n in dir(test_messenger.Messenger) if n.startswith("test_")]:
        locals()[_n] = None
    del _n

    def setUp(self):
        super().setUp()
        self.now = 1_800_000_000
        self.app.access.clock = lambda: self.now
        self.connect()
        self.order_()
        a = self.app.access
        a.name = "[::1]"
        self.six = make_server(self.app, "::1", self.srv.server_port)
        threading.Thread(target=self.six.serve_forever, daemon=True).start()
        self.addCleanup(self.six.server_close)
        self.addCleanup(self.six.shutdown)
        self.phone_server()
        self.home = f"[::1]:{self.srv.server_port}"
        self.mine = {"Host": self.home, "Cookie": f"{a.cookie}={self.cookie}"}
        self.post_ = {**self.mine, "Origin": f"http://{self.home}"}
        self.tel = {"Host": NAME}
        self.tel_ = {**self.tel, "Origin": f"https://{NAME}"}

    def ask(self, port, method, path, headers, form=None):
        """(status, body, headers) without following a redirect. port: "pc" or "phone"."""
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_port if port == "pc" else self.private.server_port, timeout=10)
        self.addCleanup(c.close)
        body = urllib.parse.urlencode(form or {}) if method == "POST" else None
        c.request(method, path, body, {"Content-Type": "application/x-www-form-urlencoded", **headers})
        r = c.getresponse()
        return r.status, r.read().decode("utf-8", "replace"), r.headers

    def unlock(self, pin=PIN):
        code, body, heads = self.ask("phone", "POST", "/lock/open", self.tel_, {"pin": pin})
        self.assertEqual(code, 200)
        cookie = heads["Set-Cookie"]
        return json.loads(body), {**self.tel_, "Cookie": cookie.split(";")[0]} if cookie else None

    def state(self):
        return self.app.access.path.read_bytes()

    EVERY = ["/", "/orders", "/orders/1", "/customers", "/customers/1", "/chats", "/more", "/phone", "/phone/pin", "/phone/setup/4", "/phone/seen", "/facebook", "/facebook/state", "/facebook/online",
             "/backup", "/app.js", "/photo/2026-01-01-aaaaaaaa.jpg", "/history/country", "/no/such/page", "/cycle/1", "/dev/run", "/favicon.ico", "//evil.example/", "/prices"]

    # ---- the computer ----

    def test_l1_nothing_without_signing_in(self):
        pages = {self.ask("pc", "GET", p, h)[:2] for p in [*self.EVERY, self.url()] for h in ({"Host": self.home}, {"Host": self.home, "Cookie": f"{self.app.access.cookie}=guess"},
                                                                                                {"Host": self.home, "Cookie": "levain=" + self.cookie})}
        self.assertEqual(len(pages), 1)  # the same page for every address, also one that does not exist
        code, html = pages.pop()
        self.assertEqual(code, 401)
        self.assertIn("This browser is not signed in", html)
        self.assertIn("<title>Levain</title>", html)
        for hidden in (SECRET, "<nav", "order", "app.js"):
            self.assertNotIn(hidden, html)
        before = self.state(), self.book("SELECT COUNT(*) FROM customer"), self.fb.key()
        for path, form in (("/", {"bake_date": "2099-01-03"}), ("/orders/new", {"name": "Zebra77"}), ("/phone/pin", {"p1": PIN, "p2": PIN}), ("/facebook/disconnect", {"chats": "delete"}),
                           (self.url() + "/send", {"text": "zebra77", "token": "t"}), ("/facebook/live", {"chat": self.chat()["slug"], "draft": "zebra77"})):
            code, html, _ = self.ask("pc", "POST", path, {"Host": self.home, "Origin": f"http://{self.home}"}, form)
            self.assertEqual(code, 401)
            self.assertIn("Not saved: this browser is not signed in", html)
            self.assertNotIn("ebra77", html)
        self.assertEqual(before, (self.state(), self.book("SELECT COUNT(*) FROM customer"), self.fb.key()))
        self.assertEqual(self.face.sent, [])
        for path in ("/style.css", "/fonts/b500.woff2"):
            self.assertEqual(self.ask("pc", "GET", path, {"Host": self.home})[0], 200)
        self.assertEqual(self.ask("pc", "GET", "/orders", self.mine)[0], 200)

    def test_a_large_form_is_read_before_it_is_refused(self):
        self.assertEqual(self.ask("pc", "POST", "/", {"Host": self.home}, {"x": "y" * 3_000_000})[0], 401)

    def test_every_page_opens_once_signed_in(self):
        for _ in range(2):  # without and with a PIN
            for p in ("/", "/more", "/phone", "/phone/pin", "/facebook", *[f"/phone/setup/{n}" for n in (1, 2, 3, 4)]):
                self.assertEqual(self.ask("pc", "GET", p, self.mine)[0], 200, p)
            self.app.access.set_pin(PIN, PIN)
            self.app.access.opened()

    def link(self):
        return "/in/" + self.app.access.new_link(self.srv.server_port).split("/in/")[1]

    def test_l2_a_link_works_once_for_ten_minutes_and_a_new_one_cancels_it(self):
        here, first = {"Host": self.home}, self.link()
        code, body, heads = self.ask("pc", "GET", first, here)
        self.assertEqual((code, heads["Location"]), (303, "/"))
        cookie = heads["Set-Cookie"]
        for part in ("HttpOnly", "SameSite=Strict", "Path=/", self.app.access.cookie):
            self.assertIn(part, cookie)
        self.assertNotIn(first[4:], cookie + body)
        self.assertEqual(self.ask("pc", "GET", "/orders", {**here, "Cookie": cookie.split(";")[0]})[0], 200)
        code, html, heads = self.ask("pc", "GET", first, here)
        self.assertEqual((code, heads["Set-Cookie"]), (401, None))
        self.assertIn("This sign-in link no longer works", html)
        self.assertEqual(self.ask("pc", "GET", first, self.mine)[2]["Location"], "/")  # already signed in: no message
        late, self.now = self.link(), self.now + 600
        self.assertEqual(self.ask("pc", "GET", late, here)[0], 401)
        old, new = self.link(), self.link()
        self.assertEqual(self.ask("pc", "GET", old, here)[0], 401)
        self.assertEqual(self.ask("pc", "GET", new, here)[0], 303)
        for guess in ("/in/", "/in/guess", "/in/%00"):
            self.link()
            self.assertEqual(self.ask("pc", "GET", guess, here)[0], 401)
        # not on the phone's port, also not with the right name
        self.assertEqual(self.ask("phone", "GET", self.link(), {"Host": self.home})[0], 403)
        self.assertNotIn(self.app.access.cookie, str(self.ask("phone", "GET", self.link(), self.tel)[2]))

    def test_l3_signed_in_after_a_restart_and_only_hashes_kept(self):
        again = Access(self.app.book)
        self.assertTrue(again.signed_in(self.cookie))
        self.assertIsNone(again.link)
        self.assertNotIn(self.cookie, self.state().decode())
        if os.name == "posix":
            self.assertEqual((again.path.stat().st_mode & 0o77, again.path.parent.stat().st_mode & 0o77), (0, 0))
        again.path.write_text("{broken")
        self.assertFalse(Access(self.app.book).signed_in(self.cookie))  # a damaged file locks; it does not open

    def test_old_browsers_make_room(self):
        a = self.app.access
        for _ in range(access.MOST + 5):
            self.now += 1
            a.sign_in(a.new_link(0).split("/in/")[1])
        self.assertEqual(len(a.s["browsers"]), access.MOST)
        self.assertFalse(a.signed_in(self.cookie))

    def test_l9_one_host_name(self):
        port = self.srv.server_port
        for name in (f"localhost:{port}", f"127.0.0.1:{port}", "[::1]", "localhost"):
            code, body, heads = self.ask("pc", "GET", "/orders?x=1", {**self.mine, "Host": name})
            self.assertEqual((code, heads["Location"], body), (302, f"http://{self.home}/orders?x=1", ""))
            self.assertEqual(self.ask("pc", "POST", "/", {**self.mine, "Host": name, "Origin": f"http://{name}"}, {"bake_date": "2099-01-03"})[0], 403)
        self.assertEqual(self.ask("pc", "GET", "//evil.example/", {"Host": "localhost"})[2]["Location"], f"http://{self.home}/evil.example/")
        for name in ("192.168.1.5", "example.com", "", "host.docker.internal", NAME, "localhost.evil.example", "::1", "[::1"):
            self.assertEqual(self.ask("pc", "GET", "/orders", {**self.mine, "Host": name})[0], 403, name)
        for h in ("Forwarded", "X-Forwarded-For", "X-Real-Ip"):
            self.assertEqual(self.ask("pc", "GET", "/orders", {**self.mine, h: "127.0.0.1"})[0], 403)

    def test_another_port_of_the_same_name_cannot_post(self):
        """Cookies are shared between ports, so the address the form came from decides."""
        for origin in (None, "null", "http://[::1]:9", "http://localhost", f"https://{self.home}", f"http://{self.home}.evil.example"):
            h = {**self.mine, **({"Origin": origin} if origin else {})}
            self.assertEqual(self.ask("pc", "POST", "/phone/pin", h, {"p1": PIN, "p2": PIN})[0], 403, origin)
        self.assertFalse(self.app.access.has_pin)

    def test_l10_two_copies_have_their_own_cookie(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertNotEqual(Access(Path(tmp) / "bakery.db").cookie, self.app.access.cookie)

    def test_files_stay_out_of_the_book_and_backups(self):
        self.app.access.set_pin(PIN, PIN)
        self.app.backups.write(self.time.date())
        for p in [self.app.book, *self.app.backups.dir.iterdir()]:
            self.assertNotIn(self.app.access.s["pin"]["hash"].encode(), p.read_bytes())

    def test_notice_shows_until_not_now(self):
        self.assertNotIn("Levain is now locked", self.ask("pc", "GET", "/", self.mine)[1])  # a new book
        self.app.access.set(notice=True)
        self.assertIn("Levain is now locked", self.ask("pc", "GET", "/", self.mine)[1])
        self.ask("pc", "POST", "/phone", self.post_, {"do": "seen"})
        self.assertNotIn("Levain is now locked", self.ask("pc", "GET", "/", self.mine)[1])
        self.assertTrue(Access(self.app.book, updated=True).s["notice"] is False)  # and not after the next start

    # ---- the PIN on the computer ----

    def test_p7_p8_setting_the_pin(self):
        for one, two, why in (("", "", "Enter all 6 digits."), ("12345", "12345", "Enter all 6"), ("１２３４８９", "１２３４８９", "Enter all 6"), ("111111", "111111", "Too easy"), ("123456", "123456", "Too easy"),
                              ("987654", "987654", "Too easy"), ("567890", "567890", "Too easy"), (PIN, OTHER, "The two PINs are different")):
            code, html, _ = self.ask("pc", "POST", "/phone/pin", self.post_, {"p1": one, "p2": two})
            self.assertEqual(code, 400)
            self.assertIn(why, html)
            self.assertNotIn(one or "no such", html.replace("run like 123456", ""))
        self.assertFalse(self.app.access.has_pin)
        code, _, heads = self.ask("pc", "POST", "/phone/pin", self.post_, {"p1": PIN, "p2": PIN})
        self.assertEqual((code, heads["Location"]), (303, "/phone?saved=1"))
        self.assertNotIn(PIN, self.state().decode())
        self.assertIn("PIN saved. Every phone is now locked.", self.ask("pc", "GET", "/phone?saved=1", self.mine)[1])

    def test_pin_without_scrypt(self):
        """The Python that comes with macOS may lack it."""
        from unittest.mock import patch
        import hashlib
        a = self.app.access
        a.set_pin(PIN, PIN)
        keep = hashlib.scrypt
        del hashlib.scrypt
        try:
            self.assertFalse(a.has_pin)  # cannot be checked any more: closed until he sets a new one
            self.assertEqual(a.try_pin(PIN), (None, {"pin": False}))
            a.set_pin(OTHER, OTHER)
            self.assertEqual(a.s["pin"]["how"], "pbkdf2")
            self.assertTrue(a.try_pin(OTHER)[0])
            self.assertFalse(a.try_pin(PIN)[0])
        finally:
            hashlib.scrypt = keep
        self.assertTrue(a.try_pin(OTHER)[0])

    def test_guide(self):
        go = lambda n, **f: self.ask("pc", "POST", f"/phone/setup/{n}", self.post_, f)
        self.assertEqual(go(1, do="next")[2]["Location"], "/phone/setup/2")
        self.assertEqual(go(2, do="later")[2]["Location"], "/phone")
        self.assertIn('href="/phone/setup/2"', self.ask("pc", "GET", "/phone", self.mine)[1])  # goes on where he stopped
        self.assertIn(f"https://{NAME}", self.ask("pc", "GET", "/phone/setup/3", self.mine)[1])
        self.assertIn("Waiting for your phone", self.ask("pc", "GET", "/phone/setup/4", self.mine)[1])  # not before the check
        self.assertIn("Nothing has opened it yet", self.ask("pc", "GET", "/phone/setup/3?check=1", self.mine)[1])
        self.assertIn("Open the address on your phone first", go(3, do="next")[1])
        self.assertEqual(go(4, p1=PIN, p2=PIN)[0], 400)
        self.ask("phone", "GET", "/", self.tel)
        self.assertIn("It works.", self.ask("pc", "GET", "/phone/setup/3", self.mine)[1])
        self.assertEqual(go(3, do="next")[2]["Location"], "/phone/setup/4")
        self.assertIn("The two PINs are different", go(4, p1=PIN, p2=OTHER)[1])
        self.assertEqual(go(4, p1=PIN, p2=PIN)[2]["Location"], "/phone/setup/4?saved=1")
        self.assertIn("unlock with your PIN", self.ask("pc", "GET", "/phone/setup/4?saved=1", self.mine)[1])
        self.app.access.address = None
        self.assertIn("does not have its private address", self.ask("pc", "GET", "/phone", self.mine)[1])
        self.app.access.set(step=3)
        html = self.ask("pc", "GET", "/phone/setup/3", self.mine)[1]
        self.assertIn("Follow step 2 of the setup, then start Levain again.", html)
        self.assertNotIn(">Continue<", html)  # there is no address to open
        self.assertIn(">Finish later<", html)

    # ---- the phone ----

    def test_p1_only_at_the_one_address(self):
        self.app.access.set_pin(PIN, PIN)
        before = self.state()
        for host in ("localhost", f"localhost:{self.private.server_port}", self.home, "mac.example.ts.net", "other.example.ts.net:8443", "127.0.0.1", "", NAME + ".evil.example"):
            for method, path in (("GET", "/"), ("GET", "/style.css"), ("GET", "/lock/state"), ("POST", "/lock/open"), ("POST", "/phone/pin")):
                code, body, heads = self.ask("phone", method, path, {"Host": host, "Origin": f"https://{NAME}", "Cookie": self.mine["Cookie"]}, {"pin": PIN, "p1": OTHER, "p2": OTHER})
                self.assertEqual((code, heads["Set-Cookie"]), (403, None), (host, path))
                self.assertNotIn("PIN", body)
        for origin in (None, "null", f"http://{NAME}", "https://evil.example"):
            code, _, heads = self.ask("phone", "POST", "/lock/open", {**self.tel, **({"Origin": origin} if origin else {})}, {"pin": PIN})
            self.assertEqual((code, heads["Set-Cookie"]), (403, None))
        self.assertEqual(self.ask("pc", "POST", "/lock/open", self.post_, {"pin": PIN})[0], 404)
        self.assertEqual(before, self.state())

    def test_l5_locked_phone_shows_nothing(self):
        for p in [x for x in self.EVERY if x != "/"]:  # no PIN yet
            self.assertEqual(self.ask("phone", "GET", p, self.tel)[2]["Location"], "/", p)
        self.assertIn("The private address works", self.ask("phone", "GET", "/", self.tel)[1])
        self.assertEqual(self.ask("phone", "POST", "/", self.tel_, {"bake_date": "2099-01-03"})[0], 401)
        self.app.access.set_pin(PIN, PIN)
        for heads in (self.tel, {**self.tel, "Cookie": self.mine["Cookie"]}, {**self.tel, "Cookie": f"{self.app.access.phone_cookie}={self.cookie}"}):  # being the computer does not help here
            pages = {self.ask("phone", "GET", p, heads)[:2] for p in [*self.EVERY, self.url()]}
            self.assertEqual(len(pages), 1)
            code, html = pages.pop()
            self.assertEqual(code, 401)
            self.assertIn("Levain is locked", html)
            self.assertIn("<title>Levain</title>", html)
            for hidden in (SECRET, "<nav", "app.js", "Every bake"):
                self.assertNotIn(hidden, html)
        before = self.book('SELECT COUNT(*) FROM "order"'), self.book("SELECT COUNT(*) FROM bake_cycle")
        for path, form in (("/", {"bake_date": "2099-01-03"}), (self.url() + "/send", {"text": "x", "token": "t"}), ("/phone/pin", {"p1": OTHER, "p2": OTHER}), ("/facebook/disconnect", {"chats": "delete"})):
            self.assertEqual(self.ask("phone", "POST", path, self.tel_, form)[0], 401)
        self.assertEqual(before, (self.book('SELECT COUNT(*) FROM "order"'), self.book("SELECT COUNT(*) FROM bake_cycle")))
        self.assertEqual(self.face.sent, [])

    def test_unlocked_phone(self):
        self.app.access.set_pin(PIN, PIN)
        said, me = self.unlock()
        self.assertEqual(said, {"left": 12 * 3600})
        heads = self.ask("phone", "POST", "/lock/open", self.tel_, {"pin": PIN})[2]
        for part in ("__Host-levain-", "; Secure", "; HttpOnly", "; SameSite=Strict", "; Path=/;"):
            self.assertIn(part, heads["Set-Cookie"])
        code, html, heads = self.ask("phone", "GET", "/more", me)
        self.assertEqual((code, heads["Cache-Control"]), (200, "no-store"))
        self.assertIn("Unlocked. Locks after 12 hours.", html)
        self.assertIn('id="gate"', html)
        self.assertNotIn('id="gate"', self.ask("pc", "GET", "/more", self.mine)[1])
        self.assertIn(SECRET, self.ask("phone", "GET", "/chats", me)[1])
        self.assertEqual(self.ask("phone", "POST", self.url() + "/send", me, {"text": "From the phone", "token": "t1"})[0], 200)
        self.assertEqual(len(self.face.sent), 1)
        # never the computer: also not with the computer's cookie as well
        both = {**me, "Cookie": me["Cookie"] + "; " + self.mine["Cookie"]}
        for path in ("/phone/pin", "/phone/setup/1", "/facebook/disconnect", "/facebook/key"):
            self.assertEqual(self.ask("phone", "POST", path, both, {"p1": OTHER, "p2": OTHER})[0], 403, path)
        self.assertEqual(self.ask("phone", "GET", "/phone/pin", both)[0], 403)
        self.assertTrue(self.app.access.try_pin(PIN)[0])
        code, _, heads = self.ask("phone", "POST", "/lock", me)
        self.assertEqual((code, heads["Location"]), (303, "/?locked=1"))
        self.assertEqual(self.ask("phone", "GET", "/more", me)[0], 401)  # the old cookie is dead too

    def test_p13_locks_after_12_hours_and_when_the_pin_changes(self):
        self.app.access.set_pin(PIN, PIN)
        me = self.unlock()[1]
        self.now += 12 * 3600 - 1
        self.assertEqual(self.ask("phone", "GET", "/more", me)[0], 200)  # no lock for not using it
        self.now += 1  # and using it does not extend it
        self.assertEqual(self.ask("phone", "GET", "/more", me)[0], 401)
        me = self.unlock()[1]
        self.now -= 100  # a clock moved back gives no extra time
        self.assertEqual(self.ask("phone", "GET", "/more", me)[0], 401)
        self.now += 100
        me, two = self.unlock()[1], self.unlock()[1]
        self.ask("pc", "POST", "/phone/pin", self.post_, {"p1": OTHER, "p2": OTHER})
        self.assertEqual([self.ask("phone", "GET", "/more", x)[0] for x in (me, two)], [401, 401])
        self.assertEqual(Access(self.app.book).phones, {})  # a restart locks every phone

    def test_p12_wrong_tries(self):
        a = self.app.access
        a.set_pin(PIN, PIN)
        me = self.unlock()[1]
        self.assertEqual(self.unlock("12")[0], {"err": "Enter all 6 digits."})  # not a try
        for left in ("4 tries", "3 tries", "2 tries", "1 try"):
            self.assertEqual(self.unlock(OTHER)[0], {"err": f"Wrong PIN. {left} left."})
        until = f"{datetime.fromtimestamp(self.now + 900, db.BKK):%H:%M}"
        self.assertEqual(self.unlock(OTHER)[0], {"until": until})
        self.assertEqual(self.unlock(PIN)[0], {"until": until})  # also the right one
        self.assertEqual(self.ask("phone", "GET", "/more", me)[0], 200)  # already unlocked stays so
        self.assertEqual(self.ask("pc", "GET", "/more", self.mine)[0], 200)
        again = Access(self.app.book, clock=lambda: self.now)  # the count survives a restart
        self.assertEqual(again.try_pin(PIN)[1], {"until": until})
        self.now += 900
        for _ in range(4):
            self.assertIn("left", self.unlock(OTHER)[0]["err"])
        self.unlock(OTHER)
        self.now += 3599
        self.assertIn("until", self.unlock(PIN)[0])  # an hour this time
        a.set_pin(OTHER, OTHER)  # a new PIN on the computer ends the wait
        self.assertIn("left", self.unlock(OTHER)[0])
        for _ in range(4):
            self.unlock(PIN)
        self.assertIn("left", self.unlock(OTHER)[0])  # a right one starts the count again
        self.assertEqual(self.unlock(PIN)[0], {"err": "Wrong PIN. 4 tries left."})

    def test_many_tries_at_once_get_five(self):
        self.app.access.set_pin(PIN, PIN)
        got, lines = [], [threading.Thread(target=lambda n=n: got.append(self.app.access.try_pin(f"20{n:04}")[1])) for n in range(20)]
        [x.start() for x in lines]
        [x.join() for x in lines]
        self.assertEqual(sum("err" in g for g in got), 4)
        self.assertEqual(self.app.access.s["wrong"], 5)

    def test_private_address(self):
        self.assertEqual(private_address(" https://Mac.Example.ts.net:8443/ "), "https://mac.example.ts.net:8443")
        self.assertEqual(private_address("https://mac.example.ts.net:443"), "https://mac.example.ts.net")
        for bad in ("http://mac.example.ts.net", "https://100.64.0.1:8443", "https://localhost", "https://mac.example.ts.net/x", "mac.example.ts.net", "https://a@mac.example.ts.net", "https://mac.example.ts.net:x"):
            with self.assertRaises(ValueError, msg=bad):
                private_address(bad)


def free():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@unittest.skipUnless(os.name == "posix", "needs a terminal")
class Window(unittest.TestCase):
    """The real program in a real terminal (Linux, not macOS), with a stand-in for the browser."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp, self.port, self.text = Path(tmp.name), free(), ""
        self.opened = self.tmp / "opened"

    def run_(self, *args, browser="true", window=True, program="app.py"):
        """browser: "true" says that it opened, "false" that it did not."""
        import pty
        fake = self.tmp / "browser"
        fake.write_text(f'#!/bin/sh\necho "$1" >> "{self.opened}"\nexit {0 if browser == "true" else 1}\n')
        fake.chmod(0o700)
        cmd = [sys.executable, str(ROOT / program), "--port", str(self.port), "--book", str(self.tmp / "data" / "bakery.db"), *args]
        env = {**os.environ, "BROWSER": str(fake) + " %s", "PATH": "/nowhere"}  # so it finds no other browser
        env.pop("DISPLAY", None)
        self.fd, end = pty.openpty() if window else os.pipe()

        def own():  # its own session with this terminal, as a Terminal window gives it; Ctrl+C counts even if this test runs in the background
            import fcntl
            import termios
            fcntl.ioctl(0, termios.TIOCSCTTY, 0)
            signal.signal(signal.SIGINT, signal.SIG_DFL)

        self.p = subprocess.Popen(cmd, env=env, stdin=end if window else subprocess.DEVNULL, stdout=end, stderr=end, start_new_session=True,
                                  preexec_fn=own if window else None)
        os.close(end)
        self.addCleanup(os.close, self.fd)
        self.addCleanup(self.p.wait)
        self.addCleanup(self.p.send_signal, signal.SIGTERM)

    def until(self, words, seconds=15):
        end = time.time() + seconds
        while words not in self.text:
            self.assertLess(time.time(), end, self.text)
            if select.select([self.fd], [], [], 0.2)[0]:
                try:
                    self.text += os.read(self.fd, 65536).decode().replace("\r\n", "\n")
                except OSError:
                    self.fail(self.text)

    def get(self, path, **headers):
        c = http.client.HTTPConnection("::1", self.port, timeout=5)
        self.addCleanup(c.close)
        c.request("GET", path, headers={"Host": f"[::1]:{self.port}", **headers})
        r = c.getresponse()
        r.read()
        return r.status

    def links(self):
        return re.findall(r"http://\[::1\]:\d+(/in/\S+)", self.text)

    def test_start_and_return(self):
        for program in ("app.py", "start.py"):
            with self.subTest(program=program):
                self.text = ""
                self.opened.unlink(missing_ok=True)
                self.port = free()
                self.run_(program=program)
                self.until("To stop Levain, press Ctrl+C.")
                self.assertIn("Levain should now be open in your browser, already signed in.", self.text)
                self.assertEqual(self.links(), [])
                self.assertNotIn("WARNING", self.text)  # this computer has IPv6
                first = self.opened.read_text().strip().split(f":{self.port}")[1]
                os.write(self.fd, b"\n")
                self.until("Do not share the link")
                self.assertEqual(self.get(first), 401)  # the new link cancelled it
                self.assertEqual(self.get(self.links()[0]), 303)
                self.assertEqual(self.get(self.links()[0]), 401)
                self.assertEqual(len(self.opened.read_text().split()), 1)  # Return shows a link; it opens nothing
                os.write(self.fd, b"\x03")  # Ctrl+C
                self.assertEqual(self.p.wait(15), 0)

    def test_no_ipv6(self):
        """A computer without IPv6, made by refusing ::1 to the real program: it still opens, and says what that means."""
        (self.tmp / "sitecustomize.py").write_text(
            "import errno, socket\nreal = socket.socket.bind\n"
            "def bind(self, at):\n"
            "    if at[0] == '::1':\n        raise OSError(errno.EADDRNOTAVAIL, 'no IPv6')\n"
            "    return real(self, at)\n"
            "socket.socket.bind = bind\n")
        for restarted in ("", "1"):
            for window in (True, False):
                with self.subTest(restarted=restarted, window=window), unittest.mock.patch.dict(os.environ, {"PYTHONPATH": str(self.tmp), "LEVAIN_RESTARTED": restarted}):
                    self.text, self.port = "", free()
                    self.run_(window=window)
                    self.until("To stop Levain, press Ctrl+C." if window else "start Levain in a Terminal window")
                    self.assertIn("WARNING: do not connect Facebook to this copy of Levain.", self.text)
                    if window:
                        os.write(self.fd, b"\n")
                        self.until("Do not share the link")
                        path = re.findall(r"http://127\.0\.0\.1:\d+(/in/\S+)", self.text)[0]
                        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
                        self.addCleanup(c.close)
                        c.request("GET", path, headers={"Host": f"127.0.0.1:{self.port}"})
                        self.assertEqual(c.getresponse().status, 303)  # he is not locked out
                    self.p.send_signal(signal.SIGTERM)
                    self.p.wait(15)

    def test_browser_did_not_open(self):
        self.run_(browser="false")
        self.until("Do not share the link")
        self.assertIn("Levain is running, but your browser did not open.", self.text)
        self.assertEqual(self.get(self.links()[0]), 303)

    def test_no_window_no_link(self):
        self.run_(window=False)
        self.until("start Levain in a Terminal window")
        time.sleep(1)
        self.assertNotIn("/in/", self.text)
        self.assertFalse(self.opened.exists())

    def test_p2_never_on_the_wifi(self):
        private = free()
        self.run_("--lan", "--private-address", "https://mac.example.ts.net:8443", "--private-port", str(private))
        self.until("To stop Levain, press Ctrl+C.")
        self.assertIn("Phones no longer open Levain over Wi-Fi, so --lan does nothing.", self.text)
        listening = subprocess.run(["sh", "-c", "cat /proc/net/tcp /proc/net/tcp6"], capture_output=True, text=True).stdout
        for port in (self.port, private):
            at = {x.split()[1].split(":")[0] for x in listening.splitlines() if x.split()[1].endswith(f":{port:04X}") and x.split()[3] == "0A"}
            self.assertTrue(at)
            self.assertLessEqual(at, {"0100007F", "00000000000000000000000001000000"})  # 127.0.0.1 and ::1


if __name__ == "__main__":
    unittest.main()
