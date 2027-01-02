"""The Facebook key's screens in a real browser. Skipped without Playwright and Chromium, like test_layout."""
import threading
import unittest
from unittest.mock import patch

from bakery import facebook as F
from tests import test_facebook_layout as FL, test_layout
from tests.fake_facebook import KEY


@unittest.skipUnless(test_layout.sync_playwright and test_layout.CHROME, "needs Playwright and Chromium")
class KeyLayout(FL.FacebookLayout):
    for _n in [n for n in dir(FL.FacebookLayout) if n.startswith("test_")]:
        locals()[_n] = None
    del _n

    def chat(self):
        return self.fb.chats[F.slug("c1")]

    def work(self):
        """The background worker, which these tests run by hand."""
        self.fb.tick()

    def set(self, kind):
        self.fb.set(checked={"kind": kind, "at": self.t(), "ok": self.t(-30)}, trouble={"ok": None, "rejected": "expired"}.get(kind, kind), slow_until=self.t(15) if kind == "slow" else 0)
        self.fb.told = (kind, self.t())

    def test_check_then_delete(self):
        """The choice about the chats stays while the key is checked, and the browser says what Facebook answered."""
        self.connect()
        p = self.page
        self.go("/facebook")
        p.get_by_role("link", name="Delete key").click()
        p.get_by_label("Delete them too").check()
        for kind, text, again in (("offline", "no internet", "Check key"), ("rejected", "Facebook rejects this key now", "Check again")):
            self.face.fail = F.Trouble(kind)
            self.press(again)
            p.get_by_text("Checking…").wait_for()
            self.work()
            p.locator("#fbkey").get_by_text(text).wait_for()
            self.assertTrue(p.get_by_label("Delete them too").is_checked())
            self.assertEqual(p.evaluate("document.activeElement.textContent"), "Check again")
        p.get_by_role("button", name="Delete key").click()
        p.get_by_text("Key deleted from this copy of Levain").wait_for()
        self.assertIn("before you deleted it", p.inner_text("main"))
        self.assertEqual((self.fb.key(), self.fb.chats), ("", {}))
        p.reload()
        self.press("OK")
        p.get_by_text("Key deleted").wait_for(state="detached")
        p.get_by_role("link", name="Connect again").click()
        p.wait_for_selector("#key")

    def test_check_on_the_settings_page(self):
        self.connect()
        self.go("/facebook")
        self.face.fail = F.Trouble("perm")
        self.press("Check key")
        self.work()
        self.page.get_by_text("Facebook refused permission").wait_for()
        self.assertEqual(self.page.evaluate("document.activeElement.textContent"), "Check key")

    def test_waiting_for_a_reply(self):
        self.connect()
        p = self.page
        self.fb.posting["x"] = "Mali Example"  # a reply on its way
        self.addCleanup(self.fb.posting.clear)
        self.go("/facebook/delete")
        p.evaluate("delwait.hidden = false")
        self.fits("delete-waiting")
        p.evaluate("delwait.hidden = true")
        # Nothing can be asked of a page that is about to change, so it notes what it shows by itself.
        p.evaluate("""() => new MutationObserver(() => { const b = document.querySelector("#delkey button");
            if (!delwait.hidden) sessionStorage.seen = [b.textContent, b.disabled, document.querySelector("#delkey fieldset").disabled] })
            .observe(document.getElementById("delkey"), {attributes: true, childList: true, subtree: true})""")
        kept = []
        t = threading.Timer(2, lambda: (kept.append(self.fb.key()), self.fb.posting.clear()))
        t.start()
        self.addCleanup(t.cancel)
        p.get_by_role("button", name="Delete key").click()
        p.get_by_text("Your chats are kept to read").wait_for()
        self.assertEqual(p.evaluate("sessionStorage.seen"), "Deleting…,true,true")
        self.assertEqual((kept, self.fb.key()), ([KEY], ""))

    def test_key_screens_fit(self):
        self.go("/facebook")
        self.fits("key-none")
        self.to_step_3()
        self.key()
        self.post("/facebook/setup/3", do="yes")
        self.go("/facebook")
        self.fits("key-setup")

    def states_fit(self, *kinds):
        self.connect()
        for kind in kinds:
            self.set(kind)
            for name, path in (("key-", "/facebook"), ("delete-", "/facebook/delete")):
                self.go(path)
                self.fits(name + kind)

    def test_working_and_rejected_fit(self):
        self.states_fit("ok", "rejected")

    def test_permission_and_no_internet_fit(self):
        self.states_fit("perm", "offline")

    def test_not_responding_and_slow_fit(self):
        self.states_fit("fb", "slow")

    def test_deleted_screens_fit(self):
        self.connect()
        with patch("pathlib.Path.unlink", side_effect=PermissionError):
            self.go("/facebook/delete")
            self.page.get_by_role("button", name="Delete key").click()
            self.page.get_by_text("The key was not deleted").wait_for()
            self.fits("delete-failed")
        c = self.fb.chats[F.slug("c1")]
        c["out"] = {"state": "unknown", "token": "t", "text": "See you Friday", "at": self.t(), "checks": 0, "until": 0}
        self.fb.save_chat(c)
        self.go("/facebook/delete")
        self.page.get_by_role("button", name="Delete key").click()
        self.page.get_by_text("We do not know if your last reply was sent").wait_for()
        self.fits("deleted")
        F.write(self.fb.dir / "key.txt", KEY)
        self.go("/facebook")
        self.fits("key-details-missing")
        self.go("/facebook/delete")
        self.fits("delete-details-missing")

    def test_other_states_fit(self):
        """A key being checked, connecting again, both Chats warnings, and a phone, which gets no buttons."""
        self.connect()
        p = self.page
        self.set("ok")
        self.fb.probe = True
        self.go("/facebook")
        p.locator("#fbkey").get_by_text("Checking…").wait_for()
        self.fits("key-checking")
        self.fb.probe = False
        self.go("/facebook/setup/3")
        self.fits("connect-again")
        for kind in ("rejected", "perm"):
            self.set(kind)
            self.go("/chats")
            self.fits("chats-" + kind)
        self.set("ok")
        with patch("bakery.web.on_this_computer", return_value=False):
            self.go("/facebook")
            p.get_by_text("use the computer running Levain").first.wait_for()
            self.assertEqual(p.locator("#fbkey button, #fbkey a").count(), 0)
            self.fits("key-phone")

    def test_step_4_permission_refused(self):
        self.to_step_3()
        self.key()
        self.post("/facebook/setup/3", do="yes")
        self.face.fail = F.Trouble("perm")
        self.fb.tick()  # looking for chats
        self.go("/facebook/setup/4")
        self.page.get_by_text("make a new key, and agree to everything").wait_for()
        self.fits("step4-perm")

    def delete(self, name, chats=False):
        p = self.page
        self.go("/facebook/delete")
        if chats:
            p.get_by_label("Delete them too").check()
        p.get_by_role("button", name="Delete key").click()
        p.get_by_text("Key deleted from this copy of Levain").wait_for()
        self.fits(name)

    def test_deleted_with_the_chats(self):
        self.connect()
        self.delete("deleted-chats-too", chats=True)

    def test_deleted_after_a_rejection(self):
        self.connect()
        self.set("rejected")
        self.delete("deleted-rejected")
        self.assertEqual(self.page.get_by_text("three dots").count(), 0)  # nothing left to cancel

    def test_reply_stays_when_the_key_is_gone(self):
        """A reply typed by hand stays in the box after each way it can fail."""
        self.connect()
        p, text = self.page, "Yes, after 5 is fine."
        self.go(self.url())
        self.press("Write a reply")
        p.fill("#box", text)
        self.fb.set(trouble="perm")
        p.locator("#send").click()
        p.get_by_text("Not sent: Facebook refused permission").wait_for()
        p.locator("#fbconn").get_by_text("Facebook refused permission").wait_for()
        self.assertEqual(p.input_value("#box"), text)
        self.assertEqual((p.inner_text("#racts").strip(), p.locator("#send").is_enabled()), ("Send", True))  # it stayed on "Sending…"
        self.fits("chat-reply-perm")
        self.fb.set(trouble=None)
        self.chat()["out"] = None
        self.go(self.url())
        p.fill("#box", text)
        self.face.answer, self.face.arrives = F.Trouble("unknown"), False
        p.locator("#send").click()
        p.get_by_text("We do not know if this was sent").wait_for()
        self.delete("deleted-reply-unknown")
        self.go(self.url())
        p.get_by_text("Look in Messenger before you send it again.").wait_for()
        self.assertEqual(p.input_value("#box"), text)
        self.assertEqual(p.locator("#copyreply").get_attribute("class"), "quiet")
        self.fits("chat-reply-unknown")

    def test_reply_sent_after_the_key_was_deleted(self):
        self.connect()
        p, text = self.page, "Yes, after 5 is fine."
        self.go(self.url())
        self.press("Write a reply")
        p.fill("#box", text)
        self.post("/facebook/delete", chats="keep")
        p.locator("#send").click()
        p.get_by_text("Not sent: your Page is not connected").wait_for()
        p.get_by_text("These are the chats you kept").wait_for()
        self.assertEqual(p.input_value("#box"), text)
        self.fits("chat-reply-off")
