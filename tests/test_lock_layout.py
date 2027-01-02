"""The lock in a real browser, over real HTTPS: a small forwarder stands in for Tailscale Serve. Skipped without Playwright and Chromium."""
import http.client
import os
import shutil
import ssl
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from bakery.web import make_server
from tests import test_facebook_layout, test_layout, test_messenger

PIN, OTHER = "482915", "135790"


def https(port, folder):
    """Ends HTTPS and passes everything on, with the Host as the browser sent it and the headers that Serve adds."""
    cert = Path(folder) / "cert.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=mac.example.ts.net", "-addext", "subjectAltName=DNS:mac.example.ts.net",
                    "-keyout", str(cert) + ".key", "-out", str(cert)], check=True, capture_output=True)

    class Forward(BaseHTTPRequestHandler):
        def pass_on(self):
            if self.server.off:
                return self.connection.close()
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            c = http.client.HTTPConnection("127.0.0.1", port(), timeout=20)
            c.putrequest(self.command, self.path, skip_host=True, skip_accept_encoding=True)
            for k, v in [*self.headers.items(), ("X-Forwarded-For", "100.64.0.7"), ("X-Forwarded-Proto", "https")]:
                c.putheader(k, v)
            c.endheaders(body)
            r = c.getresponse()
            data = r.read()
            self.send_response_only(r.status)
            for k, v in r.getheaders():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)
            c.close()
        do_GET = do_POST = pass_on

        def log_message(self, *a):
            pass

    class Quiet(ThreadingHTTPServer):
        off = False

        def handle_error(self, *a):
            pass

    s = Quiet(("127.0.0.1", 0), Forward)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, str(cert) + ".key")
    s.socket = context.wrap_socket(s.socket, server_side=True)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


@unittest.skipUnless(test_layout.sync_playwright and test_layout.CHROME and shutil.which("openssl"), "needs Playwright, Chromium and openssl")
class LockLayout(test_messenger.Messenger):
    for _n in [n for n in dir(test_messenger.Messenger) if n.startswith("test_")]:
        locals()[_n] = None
    del _n
    fits, press = (getattr(test_facebook_layout.FacebookLayout, n) for n in ("fits", "press"))

    def setUp(self):
        super().setUp()
        self.app.access.name = "[::1]"
        self.six = make_server(self.app, "::1", self.srv.server_port)
        threading.Thread(target=self.six.serve_forever, daemon=True).start()
        self.addCleanup(self.six.server_close)
        self.addCleanup(self.six.shutdown)
        self.base = f"http://[::1]:{self.srv.server_port}"
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.serve = https(lambda: self.private.server_port, tmp.name)
        self.addCleanup(self.serve.server_close)
        self.addCleanup(self.serve.shutdown)
        self.PHONE = f"https://mac.example.ts.net:{self.serve.server_port}"
        self.phone_server()
        self.chrome_args = ["--host-resolver-rules=MAP mac.example.ts.net 127.0.0.1"]
        test_layout.Layout.browser(self)
        self.errors = []
        self.addCleanup(lambda: self.assertEqual(self.errors, []))

    def tab(self, context=None):
        context = context or self.chrome.new_context(viewport={"width": 390, "height": 844}, ignore_https_errors=True)
        self.page = p = context.new_page()
        p.set_default_timeout(8000)
        p.on("pageerror", lambda x: self.errors.append(str(x)))
        p.on("dialog", lambda d: d.accept())
        return p

    def unlock(self, pin=PIN):
        self.page.locator("#pin").fill(pin)
        self.press("Unlock")

    def phone(self, path="/"):
        """A phone that has just been unlocked, on this page."""
        self.app.access.set_pin(PIN, PIN)
        p = self.tab()
        p.goto(self.PHONE + path)
        self.unlock()
        p.locator("nav.nav").wait_for()
        return p

    def hidden(self, *words):
        """What someone holding the locked phone can read or reach."""
        text = self.page.inner_text("body")
        for w in ("Bakes", "Orders", *words):
            self.assertNotIn(w, text)
        self.assertEqual(self.page.title(), "Levain")
        self.assertEqual(self.page.evaluate("[...document.querySelectorAll('nav,body>main:not(:has(.gate))')].filter(x => x.offsetParent).length"), 0)

    def lock_all(self):
        self.app.access.phones.clear()  # as after 12 hours or a restart

    def test_computer_sign_in(self):
        self.connect()
        p = self.tab()
        p.goto(self.base + "/orders")
        self.fits("lock-signed-out")
        link = self.app.access.new_link(self.srv.server_port)
        p.goto(link)
        self.assertEqual(p.url, self.base + "/")
        p.locator("nav.nav").wait_for()
        for name in ("localhost", "127.0.0.1"):  # old bookmarks: also after the move to the other name the cookie counts
            p.goto(f"http://{name}:{self.srv.server_port}/orders")
            self.assertEqual(p.url, self.base + "/orders")
            p.locator("nav.nav").wait_for()
        jar = p.context.cookies()
        self.assertEqual([(c["domain"], c["httpOnly"], c["sameSite"]) for c in jar], [("[::1]", True, "Strict")])
        self.assertEqual(p.context.cookies(f"http://localhost:{self.srv.server_port}") + p.context.cookies("http://127.0.0.1:1"), [])  # Rakazo and previews are opened at those
        self.assertEqual(p.evaluate("document.cookie"), "")
        p.goto(self.base + "/orders/new")
        p.locator("[name=name]").fill("Zebra Example")
        p.context.clear_cookies()
        p.locator("main form button:not([type=button]):visible").first.click()
        p.get_by_text("Not saved: this browser is not signed in").wait_for()
        self.assertEqual(p.locator("#signedout p").inner_text(), "Open Levain in a new tab to see how to sign in. Then come back to this tab and save again.")
        self.new_tab("#signedout a")
        self.fits("lock-not-saved")
        other = self.tab(p.context)
        other.goto(link)
        other.get_by_text("This sign-in link no longer works").wait_for()
        self.fits("lock-link-used")
        other.goto(self.app.access.new_link(self.srv.server_port))
        self.assertEqual(p.locator("[name=name]").input_value(), "Zebra Example")
        p.locator("main form button:not([type=button]):visible").first.click()
        p.wait_for_url(lambda u: "/customers/" in u)

    def test_computer_signed_out_while_writing(self):
        self.connect()
        p = self.tab()
        p.goto(self.app.access.new_link(self.srv.server_port))
        p.goto(self.base + self.url())
        p.locator("#box").fill("Yes, after 5 is fine.")
        p.wait_for_timeout(1000)
        p.context.clear_cookies()
        self.press("Send")
        p.get_by_text("Not sent: this browser is not signed in.").wait_for()
        self.assertEqual(p.locator("#rerr").inner_text(), "Not sent: this browser is not signed in. Open Levain in a new tab to sign in, then come back and press Send.")
        self.new_tab("#rerr a")
        self.fits("lock-not-sent")
        self.assertEqual(p.locator("#box").input_value(), "Yes, after 5 is fine.")
        self.assertEqual(self.face.sent, [])

    def new_tab(self, link):
        """The link opens a tab that says how to sign in, and leaves this one alone."""
        p, before = self.page, self.page.url
        with p.context.expect_page() as got:
            p.locator(link).click()
        got.value.get_by_text("How to sign in").wait_for()
        got.value.close()
        self.assertEqual(p.url, before)

    def test_done_while_signed_out_before_the_dough_day(self):
        from tests.test_now import URL
        self.req("/", {"bake_date": "2027-01-16"})
        self.req("/cycle/1", {"mix_start": "18:00", "s1": "country", "n1": "8"})
        p = self.tab()
        p.goto(self.app.access.new_link(self.srv.server_port))
        p.goto(self.base + URL)
        p.locator("#job .go").wait_for()
        p.context.clear_cookies()
        p.wait_for_timeout(800)
        p.locator("#job .go").click()
        oops = p.locator("#job .oops")
        oops.wait_for()
        self.assertRegex(oops.inner_text(), r"^Not saved\. This browser is not signed in\. Open Levain in a new tab to sign in\. You pressed Done at ([01]\d|2[0-3]):[0-5]\d\. Press it again")
        self.new_tab(".oops a")
        self.fits("lock-done-signed-out")
        p.locator("#job .alt").click()
        self.assertRegex(p.locator("#dv").input_value(), r"^([01]\d|2[0-3]):[0-5]\d$")
        p.locator("dialog").get_by_role("button", name="Save").click()
        p.locator("dialog .err a").wait_for()
        self.assertEqual(p.locator("dialog .err").inner_text(), "Not saved. This browser is not signed in. Open Levain in a new tab to sign in.")

    def test_set_up_the_phone(self):
        """Both sides of the guide, from the notice to the first unlock."""
        self.app.access.set(notice=True)
        pc = self.tab()
        pc.goto(self.app.access.new_link(self.srv.server_port))
        self.fits("lock-notice")
        pc.get_by_role("link", name="Set up my phone").click()
        for n in (1, 2):
            self.fits(f"lock-guide-{n}")
            self.press("Continue")
        self.press("Continue")
        pc.get_by_text("Open the address on your phone first").wait_for()
        pc.get_by_role("link", name="Check now").click()
        pc.get_by_text("Nothing has opened it yet").wait_for()
        self.fits("lock-guide-3-nothing")
        phone = self.tab()
        phone.goto(self.PHONE + "/orders")
        phone.get_by_text("The private address works").wait_for()
        self.assertEqual(phone.url, self.PHONE + "/")
        self.fits("lock-phone-no-pin")
        pc.get_by_text("It works.").wait_for()  # by itself
        self.page = pc
        self.fits("lock-guide-3-works")
        self.press("Continue")
        self.fits("lock-guide-4")
        pc.locator("#p1").fill(PIN)
        pc.locator("#p2").fill(OTHER)
        self.press("Save PIN")
        pc.get_by_text("The two PINs are different").wait_for()
        self.assertEqual(pc.locator("#p1").input_value(), "")
        self.fits("lock-pins-differ")
        pc.locator("#p1").fill(PIN)
        pc.get_by_label("Show what I type").check()
        self.assertEqual(pc.locator("#p1").get_attribute("type"), "text")
        pc.locator("#p2").fill(PIN)
        self.press("Save PIN")
        pc.get_by_text("unlock with your PIN").wait_for()
        self.fits("lock-guide-4-done")
        pc.get_by_role("link", name="Finish").click()
        self.fits("lock-phone-page")
        pc.get_by_role("link", name="Set a new PIN").click()
        self.fits("lock-new-pin")
        self.page = phone
        phone.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        self.unlock()
        phone.locator("nav.nav").wait_for()
        phone.goto(self.PHONE + "/more")
        phone.get_by_text("Unlocked. Locks after 12 hours.").wait_for()
        self.fits("lock-more")
        phone.goto(self.PHONE + "/phone")
        self.fits("lock-phone-on-phone")

    def test_wrong_tries_and_forgot(self):
        self.app.access.set_pin(PIN, PIN)
        p = self.tab()
        p.goto(self.PHONE + "/chats")
        p.locator("#pin").wait_for()
        self.hidden()
        self.fits("lock-locked")
        p.locator("#pin").fill(OTHER)
        p.keyboard.press("Enter")
        p.get_by_text("Wrong PIN. 4 tries left.").wait_for()
        self.assertEqual((p.locator("#pin").input_value(), p.evaluate("document.activeElement.id")), ("", "pin"))
        self.fits("lock-wrong")
        p.locator("#g-form").get_by_role("button", name="Forgot PIN").click()
        p.get_by_text("Choose Set a new PIN.").wait_for()
        self.fits("lock-forgot")
        self.press("Back")
        for _ in range(4):
            self.unlock(OTHER)
            p.wait_for_timeout(400)
        p.get_by_text("Too many wrong tries").wait_for()
        self.assertRegex(p.inner_text("#g-until"), r"^\d\d:\d\d$")
        self.assertFalse(p.locator("#pin").is_visible())
        self.fits("lock-wait")
        p.reload()
        p.get_by_text("Too many wrong tries").wait_for()
        self.app.access.set_pin(OTHER, OTHER)
        p.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        self.unlock(OTHER)
        p.locator("nav.nav").wait_for()
        self.assertEqual(p.url, self.PHONE + "/chats")  # the page he asked for

    def test_locked_while_writing_a_reply(self):
        self.connect()
        p = self.phone(self.url())
        p.locator("#box").fill("Yes, after 5 is fine.")
        self.lock_all()
        self.press("Send")
        p.get_by_text("What you typed is kept on this page.").wait_for()
        self.hidden("Mali", "after 5", "croissant")
        self.fits("lock-writing")
        self.assertEqual(self.face.sent, [])
        p.keyboard.press("Escape")
        p.keyboard.press("Escape")
        self.hidden("Mali")
        self.serve.off = True
        self.unlock()
        p.get_by_text("Could not reach Levain").wait_for()
        self.fits("lock-net")
        self.serve.off = False
        self.unlock()
        p.get_by_text("Unlocked. Nothing was saved or sent. Check it, then continue.").wait_for()
        self.assertEqual(p.locator("#box").input_value(), "Yes, after 5 is fine.")
        self.fits("lock-unlocked-again")
        p.wait_for_timeout(1500)
        self.assertEqual(self.face.sent, [])  # nothing by itself
        self.press("Send")
        p.get_by_text("Sent at").wait_for()
        self.assertEqual(len(self.face.sent), 1)

    def test_locked_while_filling_in_a_form(self):
        p = self.phone("/orders/new")
        p.locator("[name=name]").fill("Zebra Example")
        save = p.locator("main form button:not([type=button]):visible").first
        self.serve.off = True
        save.click()
        p.locator("#g-offline").wait_for()  # the page stays, with the text in it
        self.serve.off = False
        self.lock_all()
        save.click()
        p.get_by_text("What you typed is kept").wait_for()
        self.hidden("Zebra")
        self.assertEqual(self.book("SELECT COUNT(*) FROM customer")[0][0], 0)
        self.unlock()
        p.get_by_text("Nothing was saved or sent.").wait_for()
        self.assertEqual(p.locator("[name=name]").input_value(), "Zebra Example")
        p.wait_for_timeout(500)
        self.assertEqual(self.book("SELECT COUNT(*) FROM customer")[0][0], 0)
        save.click()
        p.wait_for_url(lambda u: "/customers/" in u)
        self.assertEqual(self.book("SELECT COUNT(*) FROM customer")[0][0], 1)

    def test_locks_by_itself_and_back_shows_nothing(self):
        self.connect()
        p = self.phone("/chats")
        p.get_by_text("Mali Example").wait_for()
        p.goto(self.PHONE + "/more")
        self.press("Lock")
        p.get_by_text("Locked on this phone.").wait_for()
        self.fits("lock-pressed")
        for _ in range(2):
            p.go_back()
            p.wait_for_timeout(300)
            self.hidden("Mali")
        self.unlock()
        p.locator("nav.nav").wait_for()
        # the time is up while the page is open, and there is no connection to ask
        p.goto(self.PHONE + "/chats")
        self.serve.off = True
        p.evaluate("const t = Date.now; Date.now = () => t() + 12 * 3600 * 1000 + 1000; document.dispatchEvent(new Event('visibilitychange'))")
        p.get_by_text("Levain is locked").wait_for()
        self.hidden("Mali")

    def test_locked_before_done(self):
        from tests.test_now import URL
        self.req("/", {"bake_date": "2027-01-09"})
        self.req("/cycle/1", {"mix_start": "18:00", "s1": "country", "n1": "8"})
        p = self.phone(URL)
        p.locator("#job .go").wait_for()
        name = p.locator("#job h2").inner_text()
        self.lock_all()
        p.wait_for_timeout(800)
        p.locator("#job .go").click()
        p.get_by_text("Not recorded").wait_for()
        self.hidden(name)
        self.fits("lock-before-done")
        self.unlock()
        p.get_by_text("Unlocked. Press Done if the step is finished.").wait_for()
        self.assertEqual(p.locator("#job h2").inner_text(), name)
        self.fits("lock-after-done")
        # with the time box open, which covers the page in its own way
        p.wait_for_timeout(3500)  # longer than the setup guide waits before it goes on by itself
        p.locator("#job .alt").click()
        p.locator("#dv").fill("18:10")
        self.lock_all()
        p.locator("dialog:not(#gate)").get_by_role("button", name="Save").click()
        p.locator("#pin").wait_for()
        self.hidden("finish?")
        self.unlock()
        p.wait_for_timeout(300)
        self.assertEqual(p.locator("#dv").input_value(), "18:10")
        self.assertIn("Not saved.", p.inner_text("dialog:not(#gate)"))
        p.locator("dialog:not(#gate)").get_by_role("button", name="Save").click()
        p.get_by_text("saved 18:10").first.wait_for()


if __name__ == "__main__":
    unittest.main()
