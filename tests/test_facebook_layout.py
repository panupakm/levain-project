"""Facebook screens in a real browser. Skipped without Playwright and Chromium, like test_layout."""
import os
import unittest

from bakery import facebook as F
from tests import test_facebook, test_layout
from tests.fake_facebook import KEY, PAGE

SHOTS = os.environ.get("FB_SHOTS")
SIZES = [(340, 664, 1), (390, 844, 1), (900, 800, 1), (1280, 900, 1), (390, 844, 2), (1280, 900, 2)]
if os.environ.get("FIT_SIZE"):  # one size per run, for a computer that is short of memory
    SIZES = [SIZES[int(os.environ["FIT_SIZE"])]]


@unittest.skipUnless(test_layout.sync_playwright and test_layout.CHROME, "needs Playwright and Chromium")
class FacebookLayout(test_facebook.Facebook):
    for _n in [n for n in dir(test_facebook.Facebook) if n.startswith("test_")]:
        locals()[_n] = None
    del _n

    def setUp(self):
        super().setUp()
        test_layout.Layout.browser(self)
        self.page = self.chrome.new_page(viewport={"width": 390, "height": 844})
        self.page.set_default_timeout(8000)
        self.errors = []
        self.page.on("pageerror", lambda x: self.errors.append(str(x)))
        self.page.on("dialog", lambda d: d.accept())
        self.addCleanup(lambda: self.assertEqual(self.errors, []))

    def go(self, path):
        self.page.goto(self.base + path)

    def fits(self, name):
        """No sideways scrolling and no target under 48 px (44 for links in text), at every size."""
        for w, h, text in SIZES:
            self.page.set_viewport_size({"width": w, "height": h})
            self.page.evaluate("t => { document.documentElement.style.fontSize = 16 * t + 'px' }", text)
            self.page.wait_for_timeout(80)
            with self.subTest(name=name, w=w, text=text):
                self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), w)
                cut = self.page.evaluate("""() => [...document.querySelectorAll("main .card, main .note, main .flag, main p, main button, main a.button, main textarea, main input")]
                    .filter(x => x.offsetParent && x.getBoundingClientRect().width > 1 && !x.closest("dialog, .scroll") && x.getBoundingClientRect().right > document.documentElement.clientWidth + .5).map(x => x.className + x.textContent.slice(0, 40))""")
                self.assertEqual(cut, [], "past the right edge")
                small = self.page.evaluate("""() => [...document.querySelectorAll("main button, main a.button, main summary, main .tickrow, main .chats a, main .steplist a")]
                    .filter(x => x.offsetParent && x.getBoundingClientRect().height < 47.5).map(x => x.textContent + x.getBoundingClientRect().height)""")
                self.assertEqual(small, [])
            if SHOTS:  # as tall as the page, so that the menu covers nothing
                self.page.set_viewport_size({"width": w, "height": max(h, self.page.evaluate("document.documentElement.scrollHeight"))})
                self.page.evaluate("scrollTo(0, 0)")
                self.page.screenshot(path=f"{SHOTS}/{name}-{w}{'x2' if text == 2 else ''}.png", full_page=True)
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.page.evaluate("document.documentElement.style.fontSize = ''")

    def press(self, label):
        self.page.get_by_role("button", name=label, exact=True).first.click()

    def test_from_setup_to_a_saved_order(self):
        p = self.page
        self.face.say("c1", "Mali Example", "Name: Mali\nPhone: 000-000-0001\nLoaves: 2 country, 1 cranberry\nDelivery date: Sunday 17 January\nAddress: 1 Example Road, Bangkok", self.t(-20))
        self.face.say("c2", "สมชาย ตัวอย่าง", "ขอเพิ่มมิกซ์ชีสอีก 1 ก้อนได้ไหมครับ", self.t(-90))
        self.face.say("c3", "Anna Example", "Is the multi-grain vegan?", self.t(-60 * 30))
        self.face.say("c3", "Anna Example", "Yes!", self.t(-60 * 29), me=True)
        self.go("/orders")
        self.fits("orders")
        p.get_by_role("link", name="Set it up").click()
        p.get_by_text("This computer is online").wait_for()
        self.press("Continue")
        p.get_by_text("Two things first").wait_for()
        self.fits("step1")
        p.get_by_label("I manage the shop").check()
        p.get_by_label("I can sign in").check()
        self.press("Continue")
        self.fits("step2")
        self.press("I have created it")
        p.fill("#key", "wrong")
        self.press("Check key")
        p.get_by_text("did not accept this key").wait_for()
        self.assertEqual(p.input_value("#key"), "wrong")
        self.assertEqual(p.evaluate("document.activeElement.id"), "key")
        self.fits("step3-rejected")
        p.fill("#key", KEY)
        self.press("Check key")
        p.get_by_text("Is this your shop's Page?").wait_for()
        self.assertNotIn(KEY, p.content())
        self.fits("step3-confirm")
        self.press("Yes, use this Page")
        p.get_by_text("Looking for customers' chats").wait_for()
        self.fb.tick()
        p.get_by_text("Which of these people is an ordinary customer?").wait_for()  # appears by itself
        self.fits("step4-found")
        p.get_by_label("Mali Example").check()
        self.press("Continue")
        self.fb.tick()
        p.get_by_text("Chats from the last 7 days are ticked.").wait_for()
        self.fits("step5")
        self.press("Finish setup")
        self.fb.tick()
        p.get_by_text("Your Page is connected").wait_for()
        self.fits("ready")
        p.get_by_role("link", name="Open chats").click()
        p.locator(".chats li").nth(2).wait_for()
        self.fits("chats")
        p.get_by_role("link", name="Mali Example").click()
        self.fits("chat")
        self.assertFalse(p.locator(".make").is_visible())
        self.press("Create order")
        self.assertFalse(p.locator(".talk").is_visible())
        p.set_viewport_size({"width": 1280, "height": 900})
        self.assertTrue(p.locator(".talk").is_visible() and p.locator(".make").is_visible())
        self.fits("who")
        self.press("Order")
        self.press("Add and continue to the order")
        p.get_by_text("Order for Mali Example").wait_for()
        self.assertTrue(p.locator(".make").is_visible())
        p.get_by_text("Create a new bake").wait_for(state="attached")
        p.locator("[name=q_country]").fill("2")
        p.get_by_label("Bike: Grab").check()
        p.locator("#address").fill("1 Example Road, Bangkok")
        p.locator(".cal:not([hidden]) input[value='2027-01-17']").check()
        self.press("Messages")
        self.press("Order")
        self.assertEqual(p.input_value("[name=q_country]"), "2")  # switching keeps what was typed
        self.fits("order-form")
        p.get_by_role("button", name="Save order").click()
        p.get_by_role("heading", name="Order #1 saved").wait_for()
        self.fits("saved")
        self.press("ไทย")
        p.locator("textarea[lang=th]").wait_for()
        self.press("Mark chat as done")
        p.get_by_text("chat is done").wait_for()
        self.press("Undo")
        p.get_by_text("Back in To do.").wait_for()
        for who in ("สมชาย ตัวอย่าง", "Mali Example"):
            p.get_by_role("link", name=who).click()
            self.press("Mark as done")
            self.fits("marked-done")
        p.get_by_role("link", name="Done", exact=True).click()
        self.fits("done-list")
        p.get_by_role("link", name="Mali Example").click()
        self.fits("done-chat")
        self.press("Move to To do")
        self.go("/chats")
        p.get_by_role("link", name="Mali Example").click()
        self.press("Order")
        self.fits("orders-side")
        p.get_by_role("link", name="New order").click()
        p.get_by_text("Already ordered for this bake").wait_for()
        self.fits("already-ordered")
        p.select_option("#bake", "new")
        self.assertFalse(p.get_by_text("Already ordered for this bake").is_visible())
        p.evaluate("dirty = false")
        self.press("Messages")
        p.get_by_role("link", name="Delete these messages").click()
        self.fits("delete")
        self.press("Delete messages")
        p.get_by_text("are deleted from this app").wait_for()
        self.assertEqual(p.locator(".chats li").count(), 1)

    def test_new_messages_appear_without_reloading(self):
        self.connect()
        self.go("/chats")
        self.face.say("c9", "Ploy Example", "new one", self.t())
        self.later(minutes=1)
        self.press("Check now")
        self.fb.tick()
        self.page.get_by_text("Ploy Example").wait_for()
        self.assertIn("Checked just now.", self.page.inner_text("#fbconn"))

    def test_other_screens_fit(self):
        self.connect()
        self.go("/facebook")
        self.page.get_by_label("Show Facebook chats on phones").uncheck()
        self.page.get_by_text("Saved. Chats are hidden on phones.").wait_for()
        self.assertFalse(self.fb.state["lan"])
        self.fits("settings")
        for name, path in (("delete", "/facebook/delete"), ("more", "/more"), ("backup", "/backup")):
            self.go(path)
            if name != "backup":
                self.fits(name)
        for kind in ("offline", "slow", "rejected"):
            self.face.fail = F.Trouble(kind)
            self.later(hours=2)
            self.fb.tick()
            self.go("/chats")
            self.fits("chats-" + kind)
        self.post("/facebook/disconnect", chats="keep")
        self.go("/chats")
        self.fits("chats-kept")
        self.fb.set(past=3, page=PAGE)
        F.write(self.fb.dir / "key.txt", KEY)
        for t in ("idle", "wait", "role", "none", "pub", "page", "gate", "appr", "applied"):
            self.fb.set(t=t, applied="2027-01-10")
            self.go("/facebook/setup/4")
            self.fits("step4-" + t)
        (self.fb.dir / "key.txt").unlink()
        self.go("/facebook/stop")
        self.fits("stop")
