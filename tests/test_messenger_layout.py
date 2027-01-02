"""R11 screens in a real browser. Skipped without Playwright and Chromium, like test_layout."""
import unittest
from unittest.mock import patch

from bakery import facebook as F, questions as A
from tests import test_facebook_layout, test_layout, test_messenger


@unittest.skipUnless(test_layout.sync_playwright and test_layout.CHROME, "needs Playwright and Chromium")
class MessengerLayout(test_messenger.Messenger):
    for _n in [n for n in dir(test_messenger.Messenger) if n.startswith("test_")]:
        locals()[_n] = None
    del _n
    go, fits, press = (getattr(test_facebook_layout.FacebookLayout, n) for n in ("go", "fits", "press"))

    def setUp(self):
        super().setUp()
        test_layout.Layout.browser(self)
        self.page = self.chrome.new_page(viewport={"width": 390, "height": 844})
        self.page.set_default_timeout(8000)
        self.errors = []
        self.page.on("pageerror", lambda x: self.errors.append(str(x)))
        self.page.on("dialog", lambda d: d.accept())
        self.addCleanup(lambda: self.assertEqual(self.errors, []))

    def two_orders(self):
        self.connect()
        self.order_(q_country="2", q_cranberry="1")
        self.order_("2027-01-23", q_country="", q_multigrain="1")
        self.says("#2 please leave at the gate")
        self.says("Is it ready?")
        self.says("I can come now")

    def test_matching(self):
        p = self.page
        self.connect()
        self.says("2 country please, for Sunday")
        self.go(self.url())
        self.fits("r11-looks")
        self.order_(q_country="2", q_cranberry="1")
        self.says("I'd like 1 more cheese")
        self.go(self.url())
        self.fits("r11-ask-one")
        self.order_("2027-01-23", q_country="", q_multigrain="1")
        self.says("Is it ready?")
        self.says("I can come now")
        self.go(self.url())
        self.fits("r11-ask-two")
        self.press("Orders")
        self.fits("r11-orders-side")
        self.press("Messages")
        self.press("Choose one by one")
        p.get_by_label("I can come now").uncheck()
        form = p.locator("form[data-move]:visible")
        form.get_by_role("button", name="Move").click()
        p.get_by_text("Choose where to move them.").wait_for()
        self.fits("r11-move")
        form.get_by_label("#1 ·").check()
        self.later(minutes=1)
        self.face.say("c1", test_messenger.WHO, "one more thing", self.t())  # a message that comes in now must not lose the ticks
        with self.app.lock:
            self.fb.ask("check")
        self.fb.tick()
        p.wait_for_timeout(2500)
        self.assertFalse(p.get_by_label("I can come now").is_checked())
        form.get_by_role("button", name="Move").click()
        p.get_by_text("Linked to #1. The order itself has not changed.").wait_for()
        self.fits("r11-moved")
        self.assertEqual((self.where()["Is it ready?"], self.where()["I can come now"]), (1, "?"))
        self.press("Undo")
        p.locator(".ask .choice").wait_for()
        self.assertEqual(self.where()["Is it ready?"], "?")
        p.locator(".ask").get_by_role("button", name="New order").click()
        p.get_by_text("Save the new order to link these messages to it.").wait_for()
        self.assertTrue(p.locator(".make").is_visible())
        self.fits("r11-new-order")
        self.go("/chats")
        self.fits("r11-chats")
        self.go("/orders/1")
        self.fits("r11-order")

    def test_reply(self):
        p = self.page
        self.two_orders()
        self.go(self.url())
        self.press("Write a reply")
        self.assertEqual(p.evaluate("document.activeElement.id"), "box")
        self.press("Send")
        p.get_by_text("Write a reply first.").wait_for()
        p.get_by_text("Quick answers").click()
        self.press("Next batch")
        self.press("ไทย")
        self.press("Loaf types")
        self.assertRegex(p.input_value("#box"), r"(?s)^Next batch: Saturday 16 January.*\n\nคันทรีโลฟ: \d+ บาท")
        self.fits("r11-quick")
        p.fill("#box", "Yes, after 5 is fine.")
        p.wait_for_timeout(1200)
        self.assertEqual(self.chat()["draft"], "Yes, after 5 is fine.")
        self.go(self.url())
        self.assertEqual(p.input_value("#box"), "Yes, after 5 is fine.")  # still there after leaving the page
        p.locator("#box").focus()
        p.evaluate("document.getElementById('box').setSelectionRange(3, 3)")
        top = p.evaluate("document.getElementById('box').getBoundingClientRect().top")
        self.later(minutes=1)
        self.face.say("c1", test_messenger.WHO, "Hello again\n" * 5, self.t())
        p.evaluate("lookSoon()")
        p.wait_for_timeout(600)
        self.later(seconds=5)
        self.fb.tick()
        p.evaluate("lookSoon()")
        p.get_by_text("Mali Example wrote again at").wait_for()
        self.assertEqual(p.input_value("#box"), "Yes, after 5 is fine.")
        self.assertEqual(p.evaluate("[document.activeElement.id, document.activeElement.selectionStart]"), ["box", 3])
        grew = p.evaluate("document.getElementById('box').getBoundingClientRect().top") - top
        self.assertLess(abs(grew), 160)  # only the note above the text, never the five lines of the message
        self.fits("r11-wrote-again")
        for kind in ("person", "slow", "offline", "other", "rejected", "perm"):
            self.face.answer = F.Trouble(kind, 5)
            p.locator("#send").click()
            p.locator("#rnote .flag").wait_for()
            self.assertEqual(p.input_value("#box"), "Yes, after 5 is fine.")
            self.assertEqual(p.get_by_role("link", name="Open Messenger").count(), 1, kind)
            self.assertEqual(p.get_by_text("Sending…").count(), 0, kind)
            self.fits("r11-refused-" + kind)
            self.fb.set(slow_until=0, trouble=None, no_send=False)
            self.chat()["out"] = None
            self.go(self.url())
        self.face.answer, self.face.arrives = F.Trouble("unknown"), False
        p.locator("#send").click()
        p.get_by_text("We do not know if this was sent").wait_for()
        self.assertTrue(p.locator("#send").is_disabled())
        self.fits("r11-unknown")
        for _ in range(3):
            self.fb.tick()
            self.later(seconds=11)
        p.get_by_text("Probably not sent").wait_for()
        self.fits("r11-lost")
        self.face.answer, self.face.arrives = None, True
        self.press("Send again")
        p.get_by_text("Sent at").wait_for()
        self.assertEqual(p.input_value("#box"), "")
        p.locator("#msgs").get_by_text("Yes, after 5 is fine.").first.wait_for()
        self.fits("r11-sent")
        self.later(hours=25)
        self.go(self.url())
        p.get_by_text("24-hour limit has passed").wait_for()
        p.fill("#box", "hello")
        self.press("Copy reply")
        p.get_by_text("Copied. Now paste it in Messenger.").wait_for()
        self.fits("r11-copy")
        self.assertEqual(len([t for _, t in self.face.sent]), 8)

    def test_shop_replied_in_messenger(self):
        p = self.page
        self.connect()
        self.go(self.url())
        p.fill("#box", "Yes, after 5 is fine.")
        p.evaluate("lookSoon()")
        p.wait_for_timeout(600)
        self.says("We open at 9.", me=True)
        p.evaluate("lookSoon()")
        p.get_by_text("Your shop replied in Messenger at").wait_for()
        p.get_by_text("Read that reply first.").wait_for()
        self.assertEqual(p.input_value("#box"), "Yes, after 5 is fine.")
        self.assertEqual(self.face.sent, [])
        self.fits("r11-shop-replied")

    def test_move_messages_of_a_cancelled_order(self):
        p = self.page
        self.two_orders()
        self.post("/orders/1", cancel="1")
        self.go(self.url())
        p.get_by_role("button", name="Move these messages", exact=True).first.click()
        p.locator(".grp form:visible").first.wait_for()
        self.fits("r11-move-cancelled")

    def test_summary_and_phone(self):
        p = self.page
        self.connect()
        self.order_()
        self.go(self.url() + "/saved/1")
        self.fits("r11-saved")
        p.locator("#send").dblclick()
        p.get_by_text("Sent at").wait_for()
        self.assertEqual(len(self.face.sent), 1)
        self.go(self.url() + "/saved/1")
        p.get_by_text("You already sent a summary of this order at").wait_for()
        self.face.answer = F.Trouble("other")
        p.locator("#send").click()
        p.get_by_text("Facebook refused this message").wait_for()
        self.assertEqual(p.locator("#send").count(), 0)
        p.locator("#box").press_sequentially("x")
        p.locator("#send").wait_for()
        self.fits("r11-edited-after-refusal")
        p.route("**/send", lambda r: r.abort())
        p.route("**/facebook/live", lambda r: r.abort())
        p.locator("#send").click()
        p.get_by_text("Levain is not answering.").wait_for()
        self.assertEqual(p.locator("#send").inner_text(), "Checking…")
        self.fits("r11-levain-stopped")
        p.unroute("**/send")
        p.unroute("**/facebook/live")
        self.face.answer = None
        with patch("bakery.web.on_this_computer", lambda *_: False):
            self.go(self.url())
            p.get_by_text("use the computer running it").first.wait_for()
            p.wait_for_timeout(800)
            self.assertEqual(p.locator("#send").count(), 0)
            self.fits("r11-phone")

    def test_pause(self):
        self.connect()
        self.go(self.url())
        self.page.get_by_text("New messages show within about 30 seconds.").wait_for()
        self.page.evaluate("used = Date.now() - 601000; lookSoon()")
        self.page.get_by_text("Checking is paused because you have been away for 10 minutes.").wait_for()
        self.fits("r11-paused")
        self.fb.viewing.clear()
        self.press("Check now")
        self.page.get_by_text("New messages show within about 30 seconds.").wait_for()
        self.assertTrue(self.fb.viewing)

    def test_questions(self):
        p = self.page
        self.connect()
        self.order_()
        self.go(A.AT)
        self.fits("r11-questions")
        self.go(A.AT + "/setup/1")
        self.fits("r11-guide-hold")
        self.go(A.AT + "/example")
        self.press(A.QUESTIONS[1])
        p.get_by_text("Next batch: Saturday 16 January.").wait_for()
        self.fits("r11-example")
        with patch.object(A, "MAY_GO_LIVE", True):
            self.go(A.AT)
            p.get_by_role("link", name="Set them up").click()
            self.press("Continue")
            self.fits("r11-guide2")
            self.press("Continue")
            p.get_by_role("button", name="Copy answer").nth(1).click()
            p.get_by_text("Answer copied").wait_for()
            self.press("Continue")
            p.get_by_text("Add and tick all three first").wait_for()
            for box in p.get_by_label("Added in Meta").all():
                box.check()
            self.fits("r11-guide3")
            self.press("Continue")
            self.fits("r11-guide4")
            self.press("It works")
            p.get_by_text("Up to date when you last copied it").first.wait_for()
            self.time = self.time.replace(day=14, hour=18)
            self.go("/orders")
            self.fits("r11-reminder")
            p.get_by_role("link", name="Update it").click()
            self.fits("r11-out-of-date")
            self.press("I have updated it in Meta")
            self.assertEqual(p.get_by_text("Out of date in Meta").count(), 0)


if __name__ == "__main__":
    unittest.main()
