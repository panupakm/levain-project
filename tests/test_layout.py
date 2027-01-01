"""Real browser checks at phone sizes. Skipped without Playwright and Chromium:
uv run --with playwright python3 -m unittest tests.test_layout"""
import datetime
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from tests import test_now  # not the class itself, or its tests would run again here

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None
URL = test_now.URL
CHROME = shutil.which("chromium")
BOX = """q => { const e = document.querySelector(q); if (!e || e.hidden) return null;
  const r = e.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom] }"""


@unittest.skipUnless(sync_playwright and CHROME, "needs Playwright and Chromium")
class Layout(test_now.Now):
    for _n in [n for n in dir(test_now.Now) if n.startswith("test_")]:
        locals()[_n] = None
    del _n

    def setUp(self):
        super().setUp()
        # Our own Chromium process: Playwright's close() can wait forever for its crash helper.
        home = tempfile.TemporaryDirectory(ignore_cleanup_errors=True) if sys.version_info >= (3, 10) else tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        own = subprocess.Popen([CHROME, "--headless=new", "--no-sandbox", "--remote-debugging-port=0", f"--user-data-dir={home.name}", "about:blank"],
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(own.wait)
        self.addCleanup(own.kill)
        port = Path(home.name) / "DevToolsActivePort"
        for _ in range(100):
            if port.exists() and port.read_text().strip():
                break
            time.sleep(0.1)
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        self.chrome = pw.chromium.connect_over_cdp("http://127.0.0.1:" + port.read_text().split()[0])
        self.base = f"http://127.0.0.1:{self.srv.server_port}"

    def open(self, w, h, when):
        self.clock(when)
        page = self.chrome.new_page(viewport={"width": w, "height": h})
        page.set_default_timeout(8000)
        start = datetime.datetime.fromisoformat(when + "+07:00").timestamp() * 1000
        page.add_init_script(f"const real = Date.now, t0 = real(); window.skip = 0; Date.now = () => {start} + real() - t0 + window.skip")
        page.goto(self.base + URL)
        page.evaluate("document.fonts.ready.then(() => 1)")
        return page

    def box(self, page, q):
        return page.evaluate(BOX, q)

    def late(self, page):
        """The same card with its job 1 h 46 min late: the tallest it gets."""
        page.evaluate("""() => { const d = document.getElementById("job").dataset;
          d.end = nowMin() - 106; d.start = d.end - 10; clockTick() }""")

    def apart(self, a, b):
        return a[3] <= b[1] or b[3] <= a[1] or a[2] <= b[0] or b[2] <= a[0]

    def test_done_and_undo_at_390(self):
        self.every_step(390)

    def test_done_and_undo_at_340(self):
        self.every_step(340)

    def every_step(self, w):
        page = self.open(w, 664, "2027-01-15T20:06:00")
        for n in range(23):  # late all the way, over short and long step names
            self.late(page)
            name, nav = page.inner_text("#job h2"), self.box(page, ".nav")
            done = self.box(page, "#job .go")
            with self.subTest(w=w, n=n, name=name):
                self.assertFalse(page.locator("#job .late").is_hidden())
                self.assertGreaterEqual(done[1], 0)
                self.assertLessEqual(done[3], nav[1])
                self.assertEqual(nav[3], 664)
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), w)
            page.click("#job .go")
            page.wait_for_selector("#toast:not([hidden]) button")
            self.late(page)
            card, bar, done = (self.box(page, q) for q in ("#job", "#toast", "#job .go"))
            with self.subTest(w=w, n=n, after=page.inner_text("#job h2"), card=card, bar=bar):
                self.assertTrue(self.apart(bar, card))
                self.assertTrue(self.apart(bar, nav))
                self.assertLessEqual(done[3], nav[1])
                self.assertLessEqual(bar[3], nav[1])  # Undo can be seen without scrolling
            page.evaluate("() => { window.skip += 1000 }")  # past the double-tap guard
        page.close()

    def test_finish_time_keeps_up_while_the_page_stays_open(self):
        page = self.open(390, 664, "2027-01-15T18:10:00")
        plan = page.inner_text(".finish strong")
        page.evaluate("() => { window.skip += 40 * 60000; clockTick() }")
        self.assertNotEqual(page.inner_text(".finish strong"), plan)
        shown = page.inner_text(".finish strong")
        fresh = self.open(390, 664, "2027-01-15T18:50:00")
        self.assertEqual(shown, fresh.inner_text(".finish strong"))
        self.assertIn("If you finish this step now", fresh.inner_text(".finish"))

    def test_every_page_clears_the_menu(self):
        self.req("/customers/new", {"name": "Anna"})
        for w, h in ((340, 664), (390, 664), (1000, 700), (1280, 800)):
            page = self.open(w, h, "2027-01-15T20:06:00")
            for path in ("/", "/cycle/1", URL, URL + "/weigh", URL + "/steps", "/cycle/1/prep/bake", "/cycle/1/orders", "/cycle/1/delivery", "/orders",
                         "/customers", "/customers/1", "/history/country", "/more", "/recipes/country", "/recipes/starter", "/durations", "/prices", "/backup", "/shop"):
                page.goto(self.base + path)
                page.evaluate("scrollTo(0, document.documentElement.scrollHeight)")
                with self.subTest(w=w, path=path):
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), w)
                    last, save, nav = self.box(page, "main > :nth-last-child(1 of :not([hidden]))"), self.box(page, ".save"), self.box(page, ".nav")
                    self.assertTrue(self.apart(last, nav), (last, nav))
                    self.assertTrue(save is None or self.apart(save, nav), (save, nav))
                    page.evaluate("scrollTo(0, 0)")
                    save = self.box(page, ".save")
                    self.assertTrue(save is None or save[1] >= h or self.apart(save, nav), (save, nav))
            page.close()

    def test_time_dialog_opens_over_the_menu(self):
        page = self.open(340, 664, "2027-01-15T20:06:00")
        page.click("#job .alt")
        dlg = self.box(page, "dialog")
        self.assertTrue(dlg[1] >= 0 and dlg[3] <= 664, dlg)
        page.click("dialog .main + button")
