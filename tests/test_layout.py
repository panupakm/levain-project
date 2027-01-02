"""Real browser checks at phone sizes. Skipped without Playwright and Chromium:
uv run --with playwright python3 -m unittest tests.test_layout"""
import datetime
import os
import shutil
import signal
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


def end_helpers(mark):
    """Chromium's crash helper outlives its browser and would pile up. End only those started with this test's own mark (Linux)."""
    for x in Path("/proc").glob("[0-9]*/environ"):
        try:
            if f"LEVAIN_TEST_BROWSER={mark}".encode() in x.read_bytes().split(b"\0"):
                os.kill(int(x.parent.name), signal.SIGKILL)
        except OSError:  # gone already, or not ours to read
            pass


@unittest.skipUnless(sync_playwright and CHROME, "needs Playwright and Chromium")
class Layout(test_now.Now):
    for _n in [n for n in dir(test_now.Now) if n.startswith("test_")]:
        locals()[_n] = None
    del _n

    def setUp(self):
        super().setUp()
        self.browser()

    def browser(self):
        # Our own Chromium process: Playwright's close() can wait forever for its crash helper.
        home = tempfile.TemporaryDirectory(ignore_cleanup_errors=True) if sys.version_info >= (3, 10) else tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        own = subprocess.Popen([CHROME, "--headless=new", "--no-sandbox", *(["--hide-scrollbars"] if os.environ.get("FB_SHOTS") else []), "--remote-debugging-port=0", f"--user-data-dir={home.name}", "about:blank"],
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env={**os.environ, "LEVAIN_TEST_BROWSER": home.name})
        self.addCleanup(end_helpers, home.name)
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

    def open(self, w, h, when, text=1):
        self.clock(when)
        page = self.chrome.new_page(viewport={"width": w, "height": h})
        page.set_default_timeout(8000)
        start = datetime.datetime.fromisoformat(when + "+07:00").timestamp() * 1000
        page.add_init_script(f"const real = Date.now, t0 = real(); window.skip = 0; Date.now = () => {start} + real() - t0 + window.skip")
        if text != 1:  # the browser's own text size setting
            page.add_init_script(f"new MutationObserver((_, o) => {{ if (document.documentElement) {{ document.documentElement.style.fontSize = '{16 * text}px'; o.disconnect() }} }}).observe(document, {{childList: true}})")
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
            before = page.evaluate("memo?.key")
            page.click("#job .go")
            page.wait_for_function("t => memo && memo.key !== t && !busy && document.querySelector('#toast .x')", arg=before)
            self.late(page)
            card, bar, done = (self.box(page, q) for q in ("#job", "#toast", "#job .go"))
            with self.subTest(w=w, n=n, after=page.inner_text("#job h2"), card=card, bar=bar):
                self.assertTrue(self.apart(bar, card))
                self.assertTrue(self.apart(bar, nav))
                self.assertTrue(self.apart(bar, self.box(page, ".finish")))
                self.assertEqual(page.locator("#toast").count(), 1)
                if n < 22:
                    undo, x = (self.box(page, q) for q in ("#toast button:not(.x)", "#toast .x"))
                    self.assertGreaterEqual(x[0] - undo[2], 8)
                    self.assertTrue(all(b[2] - b[0] >= 48 and b[3] - b[1] >= 48 for b in (undo, x)))
                self.assertLessEqual(done[3], nav[1])
                self.assertLessEqual(bar[3], nav[1])  # Undo can be seen without scrolling
            page.evaluate("() => { window.skip += 1000 }")  # past the double-tap guard
        page.close()

    def test_undo_stays_until_dismissed(self):
        page = self.open(390, 664, "2027-01-15T20:06:00")
        name = page.inner_text("#job h2")
        page.click("#job .go")
        page.wait_for_selector("#toast")
        text, done = page.inner_text("#toast span"), self.box(page, "#job .go")
        self.assertRegex(text, rf"^{name}, container \d, saved 20:06$")
        self.assertEqual(page.inner_text("#say"), text)
        page.wait_for_timeout(10500)
        self.assertEqual(page.inner_text("#toast span"), text)
        page.goto(self.base + URL + "/weigh")
        page.goto(self.base + URL)  # still there after looking at the weights
        self.assertEqual(page.inner_text("#toast span"), text)
        top = self.box(page, ".finish")[1]
        page.click("#toast .x")
        self.assertEqual(page.locator("#toast").count(), 0)
        self.assertEqual(self.box(page, "#job .go"), done)
        self.assertLess(self.box(page, ".finish")[1], top)
        page.reload()
        self.assertEqual(page.locator("#toast").count(), 0)

    def test_undo_works_late_and_goes_when_another_phone_moved_on(self):
        page = self.open(390, 664, "2027-01-15T20:06:00")
        name = page.inner_text("#job h2")
        page.click("#job .go")
        page.wait_for_selector("#toast")
        page.evaluate("() => { window.skip += 20 * 60000 }")
        page.click("#toast button:not(.x)")
        page.wait_for_function("document.querySelector('#toast span').textContent.startsWith('Undone')")
        self.assertEqual(page.inner_text("#job h2"), name)
        page.evaluate("() => { window.skip += 1000 }")
        page.click("#job .go")
        page.wait_for_function("document.querySelector('#toast span').textContent.includes('saved')")
        key = page.evaluate("JSON.parse(Object.values(sessionStorage)[0]).key")
        self.req(URL, {"task": key, "what": "actual", "actual": "2001"})
        page.reload()
        self.assertEqual(page.locator("#toast").count(), 0)

    def test_open_menu_item_is_heavier_and_moves_nothing(self):
        page = self.open(390, 664, "2027-01-15T20:06:00")
        where = []
        for path in ("/", "/orders", "/history/country", "/more"):
            page.goto(self.base + path)
            on = page.evaluate("""() => { const a = document.querySelector(".nav a[aria-current]"), b = document.querySelector(".nav a:not([aria-current])");
              return [a, b].map(x => [getComputedStyle(x).fontWeight, getComputedStyle(x.querySelector("svg")).strokeWidth]) }""")
            self.assertEqual(on, [["700", "3px"], ["600", "2px"]])
            where.append(page.evaluate("[...document.querySelectorAll('.nav a:not(.wide)')].map(a => a.getBoundingClientRect().left)"))
        self.assertTrue(all(w == where[0] for w in where), where)

    def test_double_size_text(self):
        for w in (340, 390):
            page = self.open(w, 664, "2027-01-15T20:06:00", 2)
            self.late(page)
            page.click("#job .go")
            page.wait_for_selector("#toast")
            for path in (URL, URL + "/weigh", URL + "/steps", "/", "/cycle/1", "/cycle/1/prep/bake", "/orders", "/orders/new", "/durations", "/more"):
                page.goto(self.base + path)
                page.evaluate("document.fonts.ready.then(() => new Promise(requestAnimationFrame))")
                with self.subTest(w=w, path=path):
                    nav = self.box(page, ".nav")
                    self.assertGreater(nav[3] - nav[1], 64)
                    labels = page.evaluate("""() => [...document.querySelectorAll(".nav a:not(.wide)")].map(a => {
                      const s = a.querySelector("span"), r = s.getBoundingClientRect(), b = a.getBoundingClientRect();
                      return r.left >= b.left && r.right <= b.right && r.top >= b.top && r.bottom <= Math.min(b.bottom, innerHeight) && s.scrollWidth <= s.offsetWidth })""")
                    self.assertEqual(labels, [True] * 4)
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), w)
                    if path == "/durations":
                        page.evaluate("scrollTo(0, 500)")
                        save = self.box(page, ".save")
                        self.assertLessEqual(abs(save[3] - nav[1]), 1)  # the Save bar sits right on top of the menu
                        page.evaluate("scrollTo(0, 0)")
                    if path == URL:
                        page.evaluate("document.querySelector('#job .go').scrollIntoView({block: 'nearest'})")
                        self.assertLessEqual(self.box(page, "#job .go")[3], nav[1])
                        self.assertTrue(self.apart(self.box(page, "#toast"), self.box(page, ".finish")))
                    page.evaluate("scrollTo(0, document.documentElement.scrollHeight)")
                    self.assertTrue(self.apart(self.box(page, "main > :nth-last-child(1 of :not([hidden]))"), nav))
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

    def test_saved_row_locks_until_edit(self):
        page = self.open(390, 664, "2027-01-15T18:00:00")
        page.goto(self.base + URL + "/weigh")
        row = page.locator("#" + page.locator("tr[data-batch]:has([data-save=actual])").first.get_attribute("id"))
        box = row.locator("[data-save=actual]")
        for grams in ("100", "120"):
            self.assertTrue(box.is_enabled())
            box.fill(grams)
            box.blur()
            row.locator(".edit").wait_for()
            self.assertFalse(box.is_enabled())
            page.reload()
            self.assertEqual((box.input_value(), box.is_enabled()), (grams, False))
            row.locator(".edit").click()
        page.close()

    def test_every_page_clears_the_menu(self):
        self.req("/customers/new", {"name": "Anna"})
        for w, h in ((340, 664), (390, 664), (1000, 700), (1280, 800)):
            page = self.open(w, h, "2027-01-15T20:06:00")
            for path in ("/", "/cycle/1", URL, URL + "/weigh", URL + "/steps", "/cycle/1/prep/bake", "/customers/1/order", "/cycle/1/delete", "/cycle/1/orders", "/cycle/1/delivery", "/orders",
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
