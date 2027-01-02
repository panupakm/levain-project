"""R10.16 to R10.19: seeing and deleting the Facebook key. Every key and name is made up; nothing here reaches the internet."""
import re
import threading
import time
from unittest.mock import patch

from bakery import facebook as F
from tests import test_facebook as T
from tests.fake_facebook import KEY, PAGE

SECRET = T.SECRET


class Key(T.Facebook):
    for _n in [n for n in dir(T.Facebook) if n.startswith("test_")]:
        locals()[_n] = None
    del _n

    def has(self, path, *texts):
        html = self.req(path)[1]
        for t in texts:
            self.assertIn(t, html)
        self.assertNotIn(KEY, html)
        return html

    def check(self, kind=None):
        self.face.fail = F.Trouble(kind) if kind else None
        self.post("/facebook", do="checkkey")
        self.fb.tick()
        self.face.fail = None

    def file(self):
        return self.fb.dir / "key.txt"

    def to_setup(self):
        self.to_step_3()
        self.key()
        self.post("/facebook/setup/3", do="yes")

    # ---- K1, K2: the entry ----

    def test_no_key(self):
        self.has("/facebook", "No key saved", "Start setup", "This is only for this copy of Levain")
        self.assertNotIn("Delete key", self.req("/facebook/delete")[1])
        self.to_step_3()
        self.has("/facebook", "No key saved", "step 3 of 5", "Stop setup")

    def test_connected(self):
        self.connect()
        html = self.has("/facebook", PAGE["name"], "Added 10 January 2027", "Working", "Facebook accepted it at 12:00 today", "Check key", "Connect again", "Delete key")
        self.assertNotIn(">" + PAGE["id"], html)
        self.assertNotIn("Disconnect", html)
        self.later(days=1)
        self.fb.set(checked={"kind": "ok", "at": self.t(-1440), "ok": 0})
        self.has("/facebook", "Facebook accepted it on Sun 10 Jan at 12:00")

    def test_during_setup(self):
        self.to_setup()
        self.has("/facebook", PAGE["name"], "Setup is at step 4 of 5: Test with a real message.", "Continue setup", "Delete key")
        self.assertNotIn("Stop setup", self.req("/facebook")[1])
        self.has("/facebook/stop", "Delete this Facebook key?", "Your place in setup is not kept")
        self.check()
        self.assertEqual((self.fb.state["past"], self.fb.state["t"]), (3, "look"))  # the setup job is still to come
        self.fb.tick()
        self.post("/facebook/delete")
        self.assertFalse(self.file().exists())
        self.has("/facebook", "Key deleted from this copy of Levain", "Start setup")
        self.assertNotIn("Your chats", self.req("/facebook")[1])
        self.assertNotIn("Facebook setup: step", self.req("/orders")[1])

    def test_key_file_without_its_details(self):
        for text in (None, "", "{broken"):
            F.write(self.file(), KEY)
            (self.fb.dir / "state.json").unlink(missing_ok=True)
            if text is not None:
                (self.fb.dir / "state.json").write_text(text)
            self.fb = self.app.fb = self.reopen_fb()
            html = self.has("/facebook", "Page unknown", "Date not recorded", "not its details", "Not checked yet", "Delete key")
            self.assertNotIn("Connect again", html)
            self.fb.tick()
            self.assertEqual(self.face.calls, [])  # it is not used
            self.check("rejected")
            self.has("/facebook", "Facebook rejected this key")
            self.assertEqual(self.face.calls.pop(), "me/conversations")
            self.post("/facebook/delete")
            self.assertFalse(self.file().exists())
            self.assertEqual(self.reopen_fb().key_state(), "none")
            self.assertFalse(self.reopen_fb().key())

    def reopen_fb(self):
        return self.reopen().fb

    def test_unreadable_key_file_can_be_deleted(self):
        self.fb.dir.mkdir(exist_ok=True)
        self.file().write_bytes(b"\xff\xfe\x00")
        self.assertNotIn("checkkey", self.has("/facebook", "Page unknown", "Delete key"))
        self.post("/facebook/delete")
        self.assertFalse(self.file().exists())

    def test_what_facebook_said(self):
        self.connect()
        bad = "Facebook rejected"
        for kind, text in (("perm", "Facebook refused permission"), ("offline", "Could not check: no internet"), ("fb", "Could not check: Facebook is not responding"),
                           ("other", "Could not check"), ("rejected", "Facebook rejected this key")):
            self.later(minutes=1)
            self.check(kind)
            html = self.has("/facebook", text)
            self.assertEqual(bad in html, kind == "rejected", kind)
            self.assertEqual(bad in self.req("/chats")[1], kind == "rejected", kind)
            if kind in ("offline", "fb", "other"):
                self.assertIn("does not mean the key stopped working. Facebook last accepted it at 12:00 today", html)
        self.check()
        self.has("/facebook", "Working")
        self.check("slow")
        html = self.has("/facebook", "asked us to slow down", "Levain tries again at about", "Delete key")
        self.assertNotIn("checkkey", html)
        self.assertNotIn(bad, html)
        calls = len(self.face.calls)
        self.post("/facebook", do="checkkey")
        self.fb.tick()
        self.assertEqual(len(self.face.calls), calls)

    def test_checks_by_the_clock_tell_rejected_from_refused(self):
        self.connect()
        for kind in ("perm", "rejected"):
            self.face.fail = F.Trouble(kind)
            self.later(hours=1)
            self.fb.tick()
            self.assertEqual((self.fb.state["trouble"], self.fb.state["checked"]["kind"]), ({"perm": "perm", "rejected": "expired"}[kind], kind))

    def test_state_from_an_older_version(self):
        """It called a refused permission and a rejected key the same, and kept no date."""
        self.connect()
        for k in ("added", "checked", "cut", "gone"):
            del self.fb.state[k]
        self.fb.set(trouble="expired")
        self.fb = self.app.fb = self.reopen_fb()
        html = self.has("/facebook", PAGE["name"], "Date not recorded", "Not checked yet")
        self.assertNotIn("Facebook rejected", html)
        self.assertNotIn("Facebook rejected", self.req("/chats")[1])
        self.face.fail = F.Trouble("perm")
        self.fb.tick()
        self.has("/facebook", "Facebook refused permission")

    # ---- K7: Check key ----

    def test_check_key_is_one_read_and_keeps_messages_out(self):
        self.connect()
        self.face.say("c1", "Mali Example", "newer", self.t())
        before = len(self.face.calls)
        self.post("/facebook", do="checkkey")
        self.assertIn("Checking…", self.req("/facebook")[1])
        self.fb.tick()
        self.assertEqual(self.face.calls[before:], [PAGE["id"] + "/conversations"])
        self.assertEqual(len(self.fb.chats[F.slug("c1")]["msgs"]), 1)
        self.assertEqual(self.face.sent, [])

    def test_results_on_the_delete_page(self):
        self.connect()
        self.assertNotIn("Facebook still accepts this key", self.has("/facebook/delete", "Delete this Facebook key?", "Check key", "Keep the key"))
        for kind, text in ((None, "Facebook still accepts this key"), ("rejected", "Facebook rejects this key now"), ("perm", "does not show that the key is cancelled"),
                           ("offline", "no internet"), ("fb", "not responding")):
            self.check(kind)
            self.has("/facebook/delete", text, "Check again", "<button>Delete key</button>")
        self.check("slow")
        self.assertNotIn("checkkey", self.has("/facebook/delete", "Try again at about", "<button>Delete key</button>"))

    def test_how_to_cancel_the_key_at_meta(self):
        """K6, as approved: three steps before deleting, two after it, none when Facebook had already rejected the key."""
        self.connect()
        both = ("To cancel the key, remove the app you made at Meta", "We have not tested it.", "you cannot undo it yourself", 'href="https://developers.facebook.com/apps" target="_blank"', "Do not choose Archive App")
        third = "After you delete the key, Levain cannot check it."
        self.assertEqual(self.has("/facebook/delete", *both, "Come back here and press Check key").count(third), 1)
        self.check()
        self.has("/facebook/delete", "If you already removed the app, that has not cancelled the key so far. You can check again")
        self.post("/facebook/delete", chats="keep")
        html = self.has("/facebook", *both)
        self.assertNotIn(third, html)
        self.assertNotIn("Come back here", html)
        self.assertNotIn("Business Integrations", html)
        self.post("/facebook", do="seen")
        self.connect()
        self.check("rejected")
        self.has("/facebook", "or after the app is removed at Meta. Checked")
        self.post("/facebook/delete", chats="keep")
        self.assertNotIn("remove the app you made", self.has("/facebook", "before you deleted it"))

    def test_the_reply_box_says_what_to_do_next(self):
        self.connect()
        for state, ready, text in (("perm", True, "Connect again, and agree to everything Facebook asks about messages. Then press Send."), ("off", False, "Copy it, then send it in Messenger.")):
            self.fb.set(ready=ready, trouble="perm" if ready else None)
            self.fb.chats[F.slug("c1")]["out"] = {"state": state, "token": "t", "text": "Hi", "at": self.t(), "checks": 0, "until": 0}
            self.has(self.url(), "Your text is still here. " + text)
        self.fb.chats[F.slug("c1")]["out"]["state"] = "left"
        html = self.has(self.url(), "We do not know if this was sent")
        box = html[html.index("We do not know if this was sent"):]
        self.assertLess(box.index("Open Messenger"), box.index('id="copyreply" class="quiet"'))

    # ---- K4, K5: deleting ----

    def test_delete_and_keep_the_chats(self):
        self.connect()
        self.has("/facebook/disconnect", "Delete this Facebook key?", "Chats already in this copy")  # an old link
        self.post("/facebook/delete", chats="keep")
        self.assertFalse(self.file().exists())
        said = ("Key deleted from this copy of Levain", "Your chats are kept to read.", "It may still work at Facebook")
        self.has("/facebook", *said, "No key saved", "Connect again")
        self.assertIn(SECRET, self.req(self.url())[1])
        self.fb = self.app.fb = self.reopen_fb()
        self.has("/facebook", *said)  # until OK, also after a restart
        self.assertNotIn("Key deleted", self.lan("/facebook")[1])
        self.post("/facebook", do="seen")
        self.assertNotIn("Key deleted", self.has("/facebook", "No key saved"))
        calls = len(self.face.calls)
        self.later(hours=2)
        self.fb.tick()
        self.assertEqual(len(self.face.calls), calls)

    def test_delete_the_chats_too(self):
        self.connect()
        self.check("rejected")
        self.post("/facebook/delete", chats="delete")
        self.has("/facebook", "Your chats were deleted from this copy too", "Facebook rejected this key at 12:00 today, before you deleted it", "Connect again")
        self.assertNotIn(SECRET.encode(), self.files())
        self.assertNotIn(KEY.encode(), self.files())

    def test_a_failure_changes_nothing(self):
        self.connect()
        with patch("pathlib.Path.unlink", side_effect=PermissionError):
            status, html = self.post("/facebook/delete", chats="delete")[:2]
        self.assertEqual(status, 400)
        self.assertIn("The key was not deleted", html)
        self.assertIn('value="delete" checked', html)
        self.assertTrue(self.fb.key() and self.fb.chats and self.fb.state["ready"])
        self.assertFalse(self.fb.closing)
        self.post("/facebook/delete", chats="delete")
        self.assertFalse(self.file().exists())

    def test_delete_during_a_check_of_the_key(self):
        self.connect()

        def cut(path):
            self.face.during = None
            self.post("/facebook/delete", chats="keep")
        self.face.during = cut
        self.check()
        self.assertEqual((self.fb.key_state(), self.fb.probe, self.fb.told, self.fb.state["checked"]), ("none", False, None, None))

    def test_stopped_just_after_the_key_went(self):
        self.connect()
        self.file().unlink()
        self.fb = self.app.fb = self.reopen_fb()
        self.assertFalse(self.fb.state["ready"])
        self.has("/facebook", "No key saved", "Connect again")

    def sending(self, answer=None):
        """Starts a reply that Facebook has not answered yet. Returns (let it go on, the thread)."""
        self.connect()
        go, there, real = threading.Event(), threading.Event(), self.face.post

        def slow(*a):
            there.set()
            go.wait(10)
            if answer:
                raise answer
            return real(*a)
        self.fb.post = slow
        t = threading.Thread(target=self.fb.send, args=(F.slug("c1"), "See you Friday", "tok"))
        t.start()
        there.wait(10)
        self.addCleanup(t.join, 10)
        self.addCleanup(go.set)
        return go, t

    def test_deleting_waits_for_a_reply(self):
        go, t = self.sending()
        done = threading.Thread(target=self.post, args=("/facebook/delete",), kwargs={"chats": "keep"})
        done.start()
        time.sleep(0.3)
        self.assertTrue(self.file().exists())
        self.assertIn('"sending": true', self.req("/facebook/state")[1])
        go.set()
        done.join(10)
        t.join(10)
        self.assertFalse(self.file().exists())
        self.assertEqual(self.fb.chats[F.slug("c1")]["msgs"][-1]["text"], "See you Friday")
        self.assertNotIn("We do not know", self.req("/facebook")[1])

    def test_reply_still_unknown_when_the_key_goes(self):
        for late in (None, F.Trouble("unknown")):
            with self.subTest(late=late), patch.object(F, "REPLY_WAIT", 0.1):
                go, t = self.sending(late)
                self.post("/facebook/delete", chats="keep")
                self.assertFalse(self.file().exists())
                self.has("/facebook", "We do not know if your last reply was sent", "a reply to Mali Example when")
                self.has(self.url(), "We do not know if this was sent", "Look in Messenger before you send it again", "Copy reply")
                go.set()
                t.join(10)
                html = self.req(self.url())[1]
                self.assertEqual("We do not know" in html, bool(late))  # an answer that comes late still counts
                self.assertNotIn("Checking…", html)
                return_to = self.fb.chats[F.slug("c1")]
                self.fb.drop_chat(return_to)
                self.face.post = type(self.face).post.__get__(self.face)
                self.fb.set(started=False, past=0, cut=False, gone=None)

    def test_a_reply_cannot_start_while_the_key_is_being_deleted(self):
        self.connect()
        self.fb.closing = True
        t = threading.Thread(target=self.fb.send, args=(F.slug("c1"), "Hi", "tok"))
        t.start()
        time.sleep(0.2)
        self.assertEqual(self.face.sent, [])
        self.fb.delete_key(type("C", (), {"execute": lambda *a: None})())
        self.fb.closing = False
        t.join(10)
        self.assertEqual(self.face.sent, [])
        self.has(self.url(), "Not sent: your Page is not connected")

    # ---- K8 ----

    def test_connect_again_says_the_old_key_may_still_work(self):
        self.assertNotIn("replaces the old one", self.req("/facebook/setup/3")[1])
        self.connect()
        self.has("/facebook/setup/3", "The new key replaces the old one in Levain", "The old key may still work at Facebook.")
        self.later(days=3)
        self.key()
        self.assertIn("New key saved.", self.post("/facebook/setup/3", do="yes")[1])
        self.has("/facebook", "Added 13 January 2027")

    # ---- K3, K9 ----

    def test_a_phone_sees_and_cannot_change(self):
        self.connect()
        html = self.lan("/facebook")[1]
        for t in (PAGE["name"], "Working", "To check or delete this key, use the computer running Levain."):
            self.assertIn(t, html)
        self.assertNotIn("<button name=\"do\" value=\"checkkey\"", html)
        self.assertIn("Use the computer", self.lan("/facebook/delete")[1])
        for path, form in (("/facebook/delete", {"chats": "delete"}), ("/facebook/disconnect", {}), ("/facebook/stop", {}), ("/facebook", {"do": "checkkey"}), ("/facebook", {"do": "seen"})):
            self.assertEqual(self.lan(path, form)[0], 403, path)
            self.assertEqual(self.req(path, form, Origin="http://evil.example")[0], 403, path)
        self.assertTrue(self.fb.key() and self.fb.chats and not self.fb.probe and not self.fb.closing)

    def test_the_key_is_only_in_its_file(self):
        self.connect()
        self.check()
        self.req("/backup", {})
        for p in self.app.book.parent.rglob("*"):
            if p.is_file() and p.name != "key.txt":
                self.assertNotIn(KEY.encode(), p.read_bytes(), p)
        for path in ("/", "/orders", "/chats", self.url(), "/facebook", "/facebook/delete", "/facebook/setup/3", "/more", "/backup"):
            html = self.req(path)[1]
            self.assertNotIn(KEY, html, path)
            self.assertNotIn(KEY[-8:], html, path)
