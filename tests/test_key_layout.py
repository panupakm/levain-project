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
        self.go(self.url())
        self.fits("chat-reply-unknown")
        F.write(self.fb.dir / "key.txt", KEY)
        self.go("/facebook")
        self.fits("key-details-missing")
        self.go("/facebook/delete")
        self.fits("delete-details-missing")
