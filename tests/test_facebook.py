"""R10: orders from Facebook messages. Nothing here reaches the internet."""
import json
import os
import re
import sqlite3
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from bakery import db, facebook as F, facebook_screens as B, orders as O
from bakery.backup import Backups
from bakery.web import App, on_this_computer
from tests.fake_facebook import KEY, PAGE, Fake
from tests.test_slice_a import Web as WebBase

T0 = datetime.fromisoformat("2027-01-10T12:00:00+07:00")
SECRET = "Hello zebra42 please"


class Facebook(WebBase):
    for _n in [n for n in dir(WebBase) if n.startswith("test_")]:
        locals()[_n] = None
    del _n

    def setUp(self):
        super().setUp()
        self.time = T0
        p = patch("bakery.db.now", lambda: self.time)
        p.start()
        self.addCleanup(p.stop)
        self.face = Fake()
        self.fb = self.plug(self.app)

    def plug(self, app):
        app.fb.get, app.fb.post, app.fb.online = self.face, self.face.post, lambda: True
        return app.fb

    def t(self, minutes=0):
        return int((self.time + timedelta(minutes=minutes)).timestamp())

    def later(self, **k):
        self.time += timedelta(**k)

    def book(self, sql, *args):
        con = db.connect(self.app.book)
        try:
            return con.execute(sql, args).fetchall()
        finally:
            con.close()

    def post(self, path, **form):
        return self.req(path, form)

    def key(self, key=KEY):
        return json.loads(self.req("/facebook/key", {"key": key})[1])

    def to_step_3(self):
        self.post("/facebook/setup/1", do="next", manage="1", sign="1")
        self.post("/facebook/setup/2", do="next")

    def connect(self, *chats):
        """All five steps, bringing in these chats."""
        if not self.face.chats:
            self.face.say("c1", "Mali Example", SECRET, self.t(-30))
        self.to_step_3()
        self.assertEqual(self.key(), {"ok": True})
        self.post("/facebook/setup/3", do="yes")
        self.fb.tick()
        self.post("/facebook/setup/4", do="real", real=F.slug(next(iter(self.face.chats))))
        self.fb.tick()
        self.post("/facebook/setup/5", do="finish", **{"pick_" + F.slug(c): "1" for c in chats or self.face.chats})
        self.fb.tick()
        self.assertTrue(self.fb.state["ready"])

    def url(self, chat="c1"):
        return "/chats/" + F.slug(chat)

    def files(self):
        return b"".join(p.read_bytes() for p in self.app.book.parent.rglob("*") if p.is_file())

    # ---- setup ----

    def test_ac10_1_setup_resumes_and_stops(self):
        self.assertIn("Get orders from your Facebook Page", self.req("/orders")[1])
        self.assertIn("Two things first", self.post("/facebook/setup/1", do="next", manage="1")[1])
        self.fb.online = lambda: False
        self.assertIn("Connect this computer, then try again", self.post("/facebook/setup/1", do="next", manage="1", sign="1")[1])
        self.fb.online = lambda: True
        self.to_step_3()
        self.assertIn("step 3 of 5", self.req("/orders")[1])
        self.assertIn("step 3 of 5", self.req("/facebook/setup/5")[1])  # later steps cannot be skipped to
        self.assertEqual(Facebook.reopen(self).fb.state["past"], 2)
        self.key()
        self.post("/facebook/setup/3", do="yes")
        self.assertTrue(self.fb.key())
        self.assertIn("Delete this Facebook key?", self.post("/facebook/stop", do="stop")[1])  # one way to delete a key
        self.assertTrue(self.fb.key())
        self.post("/facebook/delete")
        self.assertEqual(self.fb.key(), "")
        self.post("/facebook/setup/1", do="later")
        self.assertIn("Facebook setup is stopped", self.post("/facebook/stop", do="stop")[1])
        self.assertNotIn("Get orders from your", self.req("/orders")[1])
        self.assertIn("Start setup", self.req("/facebook")[1])

    def reopen(self):
        app = App(self.app.book, Backups(self.app.book))
        self.plug(app)
        return app

    def test_hide_the_card(self):
        self.assertIn("Hidden. You can set it up later", self.post("/facebook", do="hide")[1])
        self.assertNotIn("Set it up", self.req("/orders")[1])

    def test_key_states(self):
        self.to_step_3()
        self.face.say("c1", "Mali Example", "hi", self.t())
        for kind, text in (("rejected", "did not accept this key"), ("perm", "cannot read your Page"), ("offline", "No internet"), ("fb", "not responding")):
            self.face.fail = F.Trouble(kind)
            a = self.key()
            self.assertIn(text, a["html"])
            self.assertNotIn(KEY, a["html"])
        self.assertIn("Paste the key", self.key("")["html"])
        self.face.fail = F.Trouble("slow", 7)
        self.assertEqual(self.key()["wait"], 600)
        calls = len(self.face.calls)
        self.assertIn("slow down", self.key()["html"])
        self.assertEqual(len(self.face.calls), calls)  # nothing is sent while Facebook asks us to wait
        self.later(minutes=11)
        self.face.fail = None
        self.assertEqual(self.key(), {"ok": True})
        html = self.req("/facebook/setup/3")[1]
        self.assertIn(PAGE["name"], html)
        self.assertNotIn(KEY, html)
        self.assertEqual(self.fb.key(), "")  # not saved before the Page is confirmed
        self.post("/facebook/setup/3", do="no")
        self.assertIsNone(self.fb.pending)
        self.assertIn("Paste the key", self.req("/facebook/setup/3")[1])

    def test_page_name_when_the_key_may_not_look_it_up(self):
        """Seen in the Page test: /me needs a permission the key did not have."""
        self.face.me_fails = True
        self.to_step_3()
        self.assertIn("cannot tell which Page", self.key()["html"])
        self.face.say("c1", "Mali Example", "hi", self.t())
        self.key()
        html = self.req("/facebook/setup/3")[1]
        self.assertIn("Which of these is your shop", html)
        self.assertIn("Choose which one is your", self.post("/facebook/setup/3", do="yes")[1])
        self.face.say("c2", "Ann Example", "hi", self.t())
        self.key()
        self.assertIn("Is this your shop", self.req("/facebook/setup/3")[1])
        self.post("/facebook/setup/3", do="yes")
        self.assertEqual(self.fb.state["page"], PAGE)

    def test_ac10_2_inbox_opens_only_after_a_customers_text(self):
        self.to_step_3()
        self.key()
        self.face.say("c1", "Mali Example", "", self.t(-5))  # a photo without text proves nothing
        self.key()
        self.post("/facebook/setup/3", do="yes")
        self.assertIn("Looking for customers", self.req("/facebook/setup/4")[1])
        self.fb.tick()
        self.assertIn("could be read yet", self.req("/facebook/setup/4")[1])
        self.assertIn("Waiting for a new message", self.post("/facebook/setup/4", do="start")[1])
        self.fb.tick()
        self.assertEqual(self.fb.state["tests"], 0)
        for _ in range(2):
            self.later(minutes=5)
            self.fb.tick()
        self.assertIn("Nothing has arrived yet", self.req("/facebook/setup/4")[1])
        self.assertIn("published first", self.req("/facebook/setup/4")[1])
        self.face.say("c2", "Ploy Example", "test", self.t())
        self.later(minutes=5)
        self.fb.tick()
        html = self.req("/facebook/setup/4")[1]
        self.assertIn("A message arrived", html)
        self.assertIn("Choose an answer", self.post("/facebook/setup/4", do="role")[1])
        self.assertIn("does not count", self.post("/facebook/setup/4", do="role", role="yes")[1])
        self.assertEqual(self.fb.state["past"], 3)
        self.assertIn("Connect your Facebook Page", self.req("/chats")[1])
        self.post("/facebook/setup/4", do="start")
        self.face.say("c3", "Somchai Example", "hello", self.t())
        self.later(minutes=1)
        self.post("/facebook/setup/4", do="stuck")
        self.fb.tick()
        self.post("/facebook/setup/4", do="role", role="no")
        self.assertEqual(self.fb.state["past"], 4)

    def test_approval_screens(self):
        self.to_step_3()
        self.face.say("c1", "Mali Example", "", self.t(-5))
        self.key()
        self.post("/facebook/setup/3", do="yes")
        self.fb.tick()
        go = lambda do, **f: self.post("/facebook/setup/4", do=do, **f)[1]
        self.assertIn("Publish the Meta app", go("pub"))
        go("ticks", tick_name="1", tick_mail="1")
        self.assertEqual(self.reopen().fb.state["ticks"], ["name", "mail"])
        self.assertIn("public web page", go("page"))
        self.assertIn("Try publishing first", go("gate"))
        self.assertIn("see the steps", go("pubd"))
        html = go("ask")
        self.assertIn("pages_messaging", html)
        self.assertNotIn("Prototype note", html)
        self.assertIn("Sunday 10 January", go("applied"))
        self.assertIn("Waiting for Meta", self.req("/orders")[1])

    def test_step_5_choices(self):
        self.face.say("c1", "Mali Example", SECRET, self.t(-30))
        self.face.say("c2", "Old Example", "old", self.t(-60 * 24 * 20))
        self.to_step_3()
        self.key()
        self.post("/facebook/setup/3", do="yes")
        self.fb.tick()
        self.post("/facebook/setup/4", do="real", real=F.slug("c1"))
        self.fb.tick()
        html = self.req("/facebook/setup/5")[1]
        self.assertRegex(html, f'name="pick_{F.slug("c1")}" value="1" checked')
        self.assertRegex(html, f'name="pick_{F.slug("c2")}" value="1">')
        self.face.fail = F.Trouble("offline")
        self.post("/facebook/setup/5", do="finish", **{"pick_" + F.slug("c1"): "1"})
        self.fb.tick()
        self.assertIn("your choices are kept", self.req("/facebook/setup/5")[1])
        self.face.fail = F.Trouble("slow", 20)
        self.post("/facebook/setup/5", do="finish", **{"pick_" + F.slug("c1"): "1"})
        self.fb.tick()
        self.assertIn("then finishes setup", self.req("/facebook/setup/5")[1])
        self.face.fail = None
        self.later(minutes=21)
        self.fb.tick()
        self.assertIn("Your Page is connected", self.req("/facebook/setup/5")[1])
        self.assertEqual(list(self.fb.chats), [F.slug("c1")])
        self.face.say("c2", "Old Example", "answer", self.t(), me=True)  # only the shop wrote
        self.later(minutes=5)
        self.fb.tick()
        self.assertEqual(len(self.fb.chats), 1)
        self.face.say("c2", "Old Example", "thanks", self.t())
        self.later(minutes=5)
        self.fb.tick()
        self.assertEqual(len(self.fb.chats), 2)

    # ---- checking ----

    def test_ac10_3_checks_every_5_minutes_and_reads_only_changed_chats(self):
        self.connect()
        self.fb.tick()
        self.face.calls.clear()
        self.later(minutes=4)
        self.fb.tick()
        self.assertEqual(self.face.calls, [])
        self.later(minutes=1)
        self.fb.tick()
        self.assertEqual(self.face.calls, ["900/conversations"])
        for path in ("/chats", "/facebook", self.url()):
            self.req(path)
        self.fb.tick()
        self.assertEqual(len(self.face.calls), 1)  # opening pages never causes a check
        self.face.say("c1", "Mali Example", "second", self.t())
        self.later(minutes=1)
        self.post("/chats", do="check")
        self.assertIn("Checking…", self.req("/chats")[1])
        self.fb.tick()
        self.assertEqual(self.face.calls[1:], ["900/conversations", "c1"])
        self.assertIn('<span class="count">New</span>', self.req("/chats")[1])
        self.post("/chats", do="check")  # within 30 seconds: ignored
        self.assertIsNone(self.fb.busy())
        self.later(seconds=31)
        self.post("/chats", do="check")
        self.fb.tick()
        self.assertIn("No new messages", self.req("/chats")[1])

    def test_checks_at_start(self):
        self.connect()
        self.face.say("c1", "Mali Example", "while it was off", self.t())
        app = self.reopen()
        app.fb.tick()
        self.assertEqual(len(app.fb.chats[F.slug("c1")]["msgs"]), 2)

    def test_many_changed_chats_over_two_pages(self):
        self.connect()
        self.later(minutes=1)
        for n in range(60):
            self.face.say(f"n{n}", f"Person {n}", "hi", self.t())  # all in the same second
        self.later(minutes=5)
        self.fb.tick()
        self.assertEqual(len(self.fb.chats), 61)

    def test_a_check_that_stops_halfway_goes_on(self):
        self.connect()
        self.later(minutes=1)
        for n in range(3):
            self.face.say(f"n{n}", f"Person {n}", "hi", self.t(n / 10))

        def stop(path):
            if path == "n1":
                raise F.Trouble("fb")
        self.face.during = stop
        self.later(minutes=5)
        self.fb.tick()
        self.assertEqual(len(self.fb.chats), 2)
        self.assertIn("Facebook is not responding", self.req("/chats")[1])
        self.face.during = None
        self.later(minutes=5)
        self.fb.tick()
        self.assertEqual(len(self.fb.chats), 4)

    def test_ac10_6_trouble_is_named_and_the_rest_works(self):
        self.connect()
        for kind, text in (("offline", "No internet"), ("fb", "Facebook is not responding"), ("rejected", "Facebook rejected the key"), ("perm", "Facebook refused permission")):
            self.face.fail = F.Trouble(kind)
            self.later(hours=1)
            self.fb.tick()
            self.assertIn(text, self.req("/chats")[1])
            self.assertIn(SECRET, self.req(self.url())[1])
            self.assertEqual(self.req("/orders")[0], 200)
        self.assertIn("Facebook refused permission", self.req("/orders")[1])
        calls = len(self.face.calls)
        self.later(minutes=10)
        self.fb.tick()
        self.assertEqual(len(self.face.calls), calls)
        self.face.fail = None
        self.assertEqual(self.key(), {"ok": True})
        self.assertIn("New key saved.", self.post("/facebook/setup/3", do="yes")[1])
        self.fb.tick()
        self.assertNotIn("Facebook refused permission", self.req("/chats")[1])

    def test_slow_down_waits_longer_each_time(self):
        self.connect()
        self.face.fail = F.Trouble("slow")
        waits = []
        for _ in range(4):
            self.later(hours=2)
            self.fb.tick()
            waits.append((self.fb.state["slow_until"] - self.t()) // 60)
        self.assertEqual(waits, [10, 20, 40, 60])
        html = self.req("/chats")[1]
        self.assertIn("late, not lost", html)
        self.assertNotIn("Check now", html)
        calls = len(self.face.calls)
        self.later(minutes=59)
        self.post("/chats", do="check")
        self.fb.tick()
        self.assertEqual(len(self.face.calls), calls)

    def test_another_page_is_refused_when_connecting_again(self):
        self.connect()
        with patch.dict(PAGE, {"id": "901", "name": "Other"}):
            a = self.key()
        self.assertTrue(a["clear"])
        self.assertIn("another Page", a["html"])
        self.assertEqual(self.fb.key(), KEY)

    def test_errors_from_facebook(self):
        kind = lambda status, wait=0, **error: F.trouble(status, error, wait).kind
        self.assertEqual([kind(400, code=190), kind(403, code=200), kind(400, code=10), kind(400, code=613), kind(429), kind(400, code=80006), kind(500), kind(400, code=2), kind(400, code=100)],
                         ["rejected", "perm", "perm", "slow", "slow", "slow", "fb", "fb", "other"])
        head = {"X-Business-Use-Case-Usage": json.dumps({"1": [{"type": "messenger", "estimated_time_to_regain_access": 19}]})}
        self.assertEqual((F.waiting(head), F.waiting({}), F.waiting({"X-Business-Use-Case-Usage": "x"})), (19, 0, 0))
        self.assertEqual(F.when("2027-01-10T05:00:00+0000"), self.t())
        self.assertEqual(F.when(self.t()), self.t())

    # ---- chats and orders ----

    def order(self, **more):
        return {"bake": "new", "new_bake": "2027-01-16", "delivery_date": "2027-01-17", "q_country": "2", "q_cranberry": "1",
                "delivery_type": "grab", "address": "1 Example Road", "token": "tok", **more}

    def test_ac10_4_order_from_a_chat(self):
        self.connect()
        html = self.req(self.url())[1]
        self.assertIn("Who is Mali Example?", html)
        self.assertIn(SECRET, html)
        self.assertIn("Choose the customer first", self.post(self.url(), **self.order())[1])
        html = self.post(self.url(), do="add", name="Mali", phone="0811111111")[1]
        self.assertIn("Order for Mali", html)
        self.assertIn("Ordered through: FB Messenger", html)
        self.assertNotIn('type="radio" name="channel"', html)
        self.assertNotRegex(html, r'name="delivery_date"[^>]* checked')
        self.assertNotIn("zebra42", html[html.index('<form method="post" data-log>'):])  # nothing is filled in from the message
        self.assertIn("Choose the delivery date", self.post(self.url(), **self.order(delivery_date=""))[1])
        for _ in range(2):
            html = self.post(self.url(), **self.order(channel="line"))[1]
        self.assertIn("Order #1 saved", html)
        self.assertEqual([tuple(r) for r in self.book('SELECT id, channel, status FROM "order"')], [(1, "facebook", "confirmed")])
        self.assertIn("Delivery by Grab\nAddress: 1 Example Road", html)
        self.assertIn("we will tell you the fee later", html)
        self.assertIn("Order: #1<", self.req("/chats")[1])
        self.assertIn("Orders in this chat", self.req(self.url())[1])
        html = self.req(self.url() + "?new=1")[1]
        self.assertIn("Already ordered for this bake:", html)
        self.assertIn("/orders/1?edit=1", html)
        html = self.post(self.url() + "/saved/1", do="lang", lang="th")[1]
        self.assertIn("วันที่: อาทิตย์ 17 มกราคม", html)
        self.assertIn("จัดส่ง: Grab", html)

    def test_new_bake_is_mentioned_once(self):
        self.connect()
        self.post(self.url(), do="add", name="Mali")
        self.assertIn("A new bake on Saturday 16 January was added for it", self.post(self.url(), **self.order())[1])

    def test_waiting_order_says_nothing_about_paying(self):
        self.connect()
        self.post(self.url(), do="add", name="Mali")
        big = self.order(q_country="32", q_cranberry="")
        self.post(self.url(), **big)
        more = self.order(token="t2", bake="1", q_country="1", q_cranberry="")
        self.assertIn("Save as waiting", self.post(self.url(), **more)[1])
        html = self.post(self.url(), **more, wait="1")[1]
        self.assertIn("Order #2 saved as waiting", html)
        text = re.search(r'class="sumtext"[^>]*>(.*?)</textarea>', html, re.S)[1]
        self.assertIn("waiting list", text)
        self.assertNotRegex(text.lower(), r"\bpay")

    def test_same_facebook_name_is_offered_never_linked(self):
        self.req("/orders/new", {"name": "Khun M", "phone": "0811111111", "facebook": "Mali Example"})
        self.connect()
        self.assertIn("Same facebook name", self.req(self.url())[1])
        self.assertFalse(self.book("SELECT 1 FROM fb_chat WHERE customer_id IS NOT NULL"))
        self.assertIn("Order for Khun M", self.post(self.url(), do="link", use="1")[1])
        html = self.post(self.url(), do="add", name="Other", phone="0811111111")[1]
        self.assertIn("This may be someone you already have", html)
        self.assertIn("Order for Khun M", self.post(self.url(), do="add", name="Other", phone="0811111111", use="1")[1])

    def test_changing_the_customer_keeps_saved_orders(self):
        self.connect()
        self.post(self.url(), do="add", name="Mali")
        self.post(self.url(), **self.order())
        self.assertIn("Who is Mali Example?", self.req(self.url() + "?edit=1")[1])
        self.post(self.url(), do="add", name="Ann")
        self.assertEqual(self.book('SELECT customer_id FROM "order"')[0][0], 1)
        self.assertIn("Customer: Ann", self.req("/chats")[1])

    def test_deleting_the_bake_keeps_the_chat(self):
        self.connect()
        self.post(self.url(), do="add", name="Mali")
        self.post(self.url(), **self.order())
        self.req("/cycle/1/delete", {"orders": "1", "sure": "1"})
        con = db.connect(self.app.book)
        from bakery import records as R
        if R.cycle(con, 1):
            R.delete_cycle(con, 1)
            con.commit()
        con.close()
        self.assertIn("Customer: Mali", self.req("/chats")[1])

    def test_done_undo_and_coming_back(self):
        self.connect()
        html = self.post(self.url(), do="done")[1]
        self.assertIn("chat is done", html)
        self.assertIn("Nothing to do", html)
        self.assertIn("Mali Example", self.req("/chats/done")[1])
        self.assertIn("Back in To do", self.post("/chats", do="undo", chat=F.slug("c1"))[1])
        self.post(self.url(), do="done")
        self.face.say("c1", "Mali Example", "your answer", self.t(), me=True)
        self.later(minutes=5)
        self.fb.tick()
        self.assertFalse(self.fb.chats[F.slug("c1")]["todo"])  # the shop's own message does not reopen it
        self.face.say("c1", "Mali Example", "one more", self.t())
        self.later(minutes=5)
        self.fb.tick()
        c = self.fb.chats[F.slug("c1")]
        self.assertEqual((c["todo"], c["new"], c["done_at"]), (True, True, None))

    def test_new_count_in_the_menu(self):
        self.connect()
        self.assertIn(", 1 new chat<", self.req("/")[1])
        self.req(self.url())
        self.assertNotIn("new chat", self.req("/")[1])

    def test_photos_and_older_messages(self):
        for n in range(25):
            self.face.say("c1", "Mali Example", f"m{n}", self.t(-60 + n))
        self.face.say("c1", "Mali Example", "", self.t(-5), attachments={"data": [{"mime_type": "image/jpeg"}]})
        self.connect()
        html = self.req(self.url())[1]
        self.assertIn("Sent a photo. Open Messenger to see it.", html)
        self.assertIn("latest 20", html)
        self.assertNotIn(">m3<", html)

    def test_text_from_a_message_is_escaped(self):
        self.face.say("c1", "<b>Mali</b>", "<script>x</script>", self.t())
        self.connect()
        for path in ("/chats", self.url(), self.url() + "/delete"):
            html = self.req(path)[1]
            self.assertNotIn("<b>Mali", html)
            self.assertNotIn("<script>x", html)

    # ---- where things are kept ----

    def test_ac10_7_no_text_name_or_key_in_the_book_or_pages(self):
        self.connect()
        self.req("/backup", {})
        for p in [self.app.book, *self.app.backups.dir.glob("*.db")]:
            raw = p.read_bytes()
            for word in (SECRET, "Mali Example", KEY):
                self.assertNotIn(word.encode(), raw, p.name)
        for path in ("/", "/orders", "/chats", self.url(), "/facebook", "/facebook/setup/3", "/facebook/state", "/more", "/backup"):
            self.assertNotIn(KEY, self.req(path)[1], path)
        if os.name == "posix":
            for p in self.fb.dir.iterdir():
                self.assertEqual(p.stat().st_mode & 0o77, 0, p.name)
            self.assertEqual(self.fb.dir.stat().st_mode & 0o77, 0)

    def lan(self, path, form=None, host="192.168.1.5"):
        return self.req(path, form, Host=host)

    def test_ac10_8_phones(self):
        self.connect()
        self.assertIn(SECRET, self.lan(self.url())[1])
        self.assertIn("open this chat on the computer", self.lan(self.url())[1])
        self.post("/facebook", do="lan")
        for path in ("/chats", self.url(), self.url() + "/delete"):
            html = self.lan(path)[1]
            self.assertIn("turned off on phones", html)
            self.assertNotIn(SECRET, html)
            self.assertNotIn("Mali", html)
        self.assertNotIn("new chat", self.lan("/")[1])
        self.assertEqual(self.lan(self.url(), {"do": "done"})[0], 403)
        self.assertEqual(self.lan("/orders")[0], 200)
        self.assertIn(SECRET, self.req(self.url())[1])
        self.assertIn("To check or delete this key, use the computer running Levain.", self.lan("/facebook")[1])
        self.assertNotRegex(self.lan("/facebook")[1], "/facebook/(delete|disconnect)|checkkey|Delete key<|Connect again")

    def test_protected_actions_need_this_computer(self):
        self.connect()
        last = self.fb.chats[F.slug("c1")]["msgs"][-1]["id"]
        for headers in ({"Host": "192.168.1.5"}, {"Host": "100.64.0.9:8020"}, {"X-Forwarded-For": "127.0.0.1"}):
            for path, form in (("/facebook/key", {"key": KEY}), ("/facebook/setup/3", {"do": "yes"}), ("/facebook/setup/4", {"do": "start"}), ("/facebook/setup/5", {"do": "finish"}),
                               ("/facebook/disconnect", {"chats": "delete"}), ("/facebook/stop", {}), ("/facebook", {"do": "lan"}), ("/facebook/delete", {"chats": "delete"}), ("/facebook", {"do": "checkkey"}), ("/facebook", {"do": "seen"}), (self.url() + "/delete", {"upto": last})):
                self.assertEqual(self.req(path, form, **headers)[0], 403, (path, headers))
        self.assertTrue(self.fb.key() and self.fb.chats and self.fb.state["lan"])
        for client, host, ok in (("127.0.0.1", "localhost:8020", True), ("127.0.0.1", "127.0.0.1", True), ("::1", "[::1]:8020", True), ("192.168.1.9", "localhost", False),
                                 ("127.0.0.1", "192.168.1.5", False), ("127.0.0.1", "example.com", False), ("127.0.0.1", "", False)):
            self.assertEqual(on_this_computer(client, host), ok, (client, host))

    def test_setup_steps_3_to_5_show_nothing_on_a_phone(self):
        self.to_step_3()
        self.assertNotIn('id="key"', self.lan("/facebook/setup/3")[1])
        self.face.say("c1", "Mali Example", SECRET, self.t())
        self.key()
        self.assertNotIn(PAGE["name"], self.lan("/facebook/setup/3")[1])
        self.post("/facebook/setup/3", do="yes")
        self.fb.tick()
        self.assertNotIn("Mali", self.lan("/facebook/setup/4")[1])

    # ---- deleting ----

    def wipe(self, chat="c1"):
        last = self.fb.chats[F.slug(chat)]["msgs"][-1]["id"]
        return self.post(self.url(chat) + "/delete", upto=last)[1]

    def test_ac10_9_delete_messages(self):
        self.connect()
        self.post(self.url(), do="add", name="Customer One")
        self.assertIn("No order is linked", self.req(self.url() + "/delete")[1])
        self.post(self.url(), **self.order())
        self.assertNotIn("No order is linked", self.req(self.url() + "/delete")[1])
        self.assertIn(SECRET.encode(), self.files())
        self.assertIn("are deleted from this app", self.wipe())
        self.assertNotIn(SECRET.encode(), self.files())  # AC10.13
        self.assertNotIn(b"Mali Example", self.files())
        self.assertIn("These messages were deleted", self.req(self.url())[1])
        self.assertEqual(self.req("/chats/" + "0" * 24)[0], 404)
        self.assertEqual(len(self.book('SELECT * FROM "order"')), 1)
        self.assertEqual(self.book("SELECT customer_id FROM fb_chat")[0][0], 1)
        self.assertEqual(len(self.book("SELECT * FROM customer")), 1)

    def test_ac10_12_deleted_messages_stay_away(self):
        self.connect()
        self.post(self.url(), do="add", name="Customer One")
        self.wipe()
        self.face.say("c1", "Mali Example", "ok", self.t(1), me=True)
        self.later(minutes=6)
        self.fb.tick()
        self.assertEqual(self.fb.chats, {})
        self.face.say("c1", "Mali Example", "new words", self.t())
        self.later(minutes=6)
        self.fb.tick()
        html = self.req(self.url())[1]
        self.assertIn("new words", html)
        self.assertNotIn(SECRET, html)
        self.assertIn("You deleted the earlier messages from this app on Sun 10 Jan", html)
        self.assertNotIn("latest 20", html)
        self.assertIn("Order for Customer One", html)

    def test_message_that_arrives_while_the_delete_page_is_open_is_kept(self):
        self.connect()
        last = self.fb.chats[F.slug("c1")]["msgs"][-1]["id"]
        self.face.say("c1", "Mali Example", "wait, add one", self.t())
        self.later(minutes=5)
        self.fb.tick()
        self.post(self.url() + "/delete", upto=last)
        self.assertEqual([m["text"] for m in self.fb.chats[F.slug("c1")]["msgs"]], ["wait, add one"])
        self.assertNotIn(SECRET.encode(), self.files())

    def test_messages_in_the_same_second_as_the_cut_off(self):
        t = self.t(-3)
        self.face.say("c1", "Mali Example", "one", t, "a")
        self.face.say("c1", "Mali Example", "two", t, "b")
        self.connect()
        self.wipe()
        self.face.say("c1", "Mali Example", "three", t, "c")
        self.face.say("c1", "Mali Example", "four", self.t(), "d")
        self.later(minutes=5)
        self.fb.tick()
        self.assertEqual([m["text"] for m in self.fb.chats[F.slug("c1")]["msgs"]], ["three", "four"])

    def test_delete_while_a_check_is_running(self):
        self.connect()
        self.face.say("c1", "Mali Example", "newer", self.t())
        self.later(minutes=5)

        def wipe_now(path):
            if path == "c1":
                self.face.during = None
                self.wipe()
        self.face.during = wipe_now
        self.fb.tick()
        self.assertEqual([m["text"] for m in self.fb.chats[F.slug("c1")]["msgs"]], ["newer"])
        self.assertNotIn(SECRET.encode(), self.files())

    def test_disconnect_while_a_check_is_running(self):
        self.connect()
        self.face.say("c1", "Mali Example", "newer", self.t())
        self.later(minutes=5)

        def cut(path):
            if path == "c1":
                self.face.during = None
                self.post("/facebook/disconnect", chats="delete")
        self.face.during = cut
        self.fb.tick()
        self.assertEqual((self.fb.chats, self.fb.state["ready"], self.fb.key()), ({}, False, ""))

    def test_deletion_cut_short_is_finished_at_the_next_start(self):
        self.connect()
        c = self.fb.chats[F.slug("c1")]
        with patch.object(F.Facebook, "_keep", side_effect=OSError):
            self.wipe()
        self.assertIn(SECRET.encode(), self.files())
        self.assertEqual(self.reopen().fb.chats, {})
        self.assertNotIn(SECRET.encode(), self.files())
        self.assertTrue(c)

    def test_restore_keeps_cut_offs_and_connection(self):
        self.connect()
        self.req("/backup", {})
        name = self.app.backups.daily()[0].name
        self.post(self.url(), do="add", name="Customer One")
        self.wipe()
        self.assertIn("Facebook chats stay as they are", self.req(f"/backup/restore/{name}")[1])
        self.req(f"/backup/restore/{name}", {"sure": "yes"})
        self.face.say("c1", "Mali Example", "after", self.t())
        self.later(minutes=6)
        self.fb.tick()
        self.assertEqual([m["text"] for m in self.fb.chats[F.slug("c1")]["msgs"]], ["after"])
        self.assertIn("You restored the book from Sun 10 Jan", self.req("/chats")[1])
        self.assertNotIn("You restored", self.post("/chats", do="restored")[1])
        self.assertTrue(self.fb.state["ready"])

    def test_backup_opened_on_a_new_computer(self):
        self.connect()
        for p in self.fb.dir.iterdir():
            p.unlink()
        self.fb.dir.rmdir()
        self.app.fb = self.plug(self.reopen())
        self.fb = self.app.fb
        for path in ("/orders", "/chats", "/facebook"):
            self.assertIn("Connect your Page again", self.req(path)[1], path)
        self.key()
        self.assertIn("Looking for chats", self.post("/facebook/setup/3", do="yes")[1])
        self.fb.tick()
        self.post("/facebook/setup/5", do="finish", **{"pick_" + F.slug("c1"): "1"})
        self.fb.tick()
        self.assertIn(SECRET, self.req(self.url())[1])

    def test_ac10_14_disconnect(self):
        self.connect()
        self.assertIn("kept to read", self.post("/facebook/disconnect", chats="keep")[1])
        self.assertEqual(self.fb.key(), "")
        self.assertIn("Your Page is not connected", self.req("/chats")[1])
        self.assertIn(SECRET, self.req(self.url())[1])
        self.assertIn("step 3 of 5", self.req("/orders")[1])
        self.assertIn('/facebook/setup/3">Connect again', self.req("/facebook")[1])
        calls = len(self.face.calls)
        self.later(hours=1)
        self.fb.tick()
        self.assertEqual(len(self.face.calls), calls)
        self.key()
        self.post("/facebook/setup/3", do="yes")
        self.fb.tick()
        self.post("/facebook/setup/4", do="real", real=F.slug("c1"))
        self.fb.tick()
        self.post("/facebook/setup/5", do="finish", **{"pick_" + F.slug("c1"): "1"})
        self.fb.tick()
        self.post("/facebook/disconnect", chats="delete")
        self.assertNotIn(SECRET.encode(), self.files())

    # ---- 90 days ----

    def test_ac10_10_done_chats_go_after_90_days(self):
        self.face.say("c2", "Ann Example", "still to do", self.t(-10))
        self.face.say("c1", "Mali Example", SECRET, self.t(-30))
        self.connect("c1", "c2")
        self.post(self.url(), do="add", name="Customer One")
        self.post(self.url(), do="done")
        self.assertIn("Will be deleted Sat 10 Apr", self.req("/chats/done")[1])
        self.assertIn("Marked done on Sun 10 Jan. The messages will be deleted from this app on Sat 10 Apr", self.req(self.url())[1])
        self.later(days=89, hours=11)  # Friday 9 April, 23:00
        self.fb.tick()
        self.assertIn(F.slug("c1"), self.fb.chats)
        self.later(hours=1)
        self.fb.tick()
        self.assertEqual(list(self.fb.chats), [F.slug("c2")])  # To do is never deleted by itself
        self.assertNotIn(SECRET.encode(), self.files())
        self.face.say("c1", "Mali Example", "hello again", self.t())
        self.later(minutes=5)
        self.fb.tick()
        html = self.req(self.url())[1]
        self.assertIn("90 days after you marked the chat done", html)
        self.assertNotIn("You deleted", html)
        self.assertIn("Order for Customer One", html)

    def test_wrote_while_the_app_was_off_past_day_90(self):
        self.connect()
        self.post(self.url(), do="done")
        self.later(days=89)
        self.face.say("c1", "Mali Example", "day 89", self.t())
        self.later(days=3)
        app = self.reopen()
        app.fb.tick()
        self.assertEqual(len(app.fb.chats[F.slug("c1")]["msgs"]), 2)

    def test_done_chats_without_an_order_are_pointed_out(self):
        self.face.say("c1", "Mali Example", SECRET, self.t(-30))
        self.face.say("c2", "Ann Example", "bread?", self.t(-10))
        self.connect()
        self.assertIn("No order is linked to this chat.</strong> If they asked for bread, press Undo", self.post(self.url(), do="done")[1])
        self.later(days=75)
        self.assertNotIn("with no order", self.req("/chats")[1])
        self.later(days=1)
        self.assertIn("A Done chat with no order will be deleted Sat 10 Apr", self.req("/chats")[1])
        self.post(self.url("c2"), do="done")
        self.later(days=13)
        self.fb.tick()
        self.assertIn("A Done chat", self.req("/chats")[1])
        self.later(days=1)
        self.fb.tick()
        self.assertIn("Last automatic deletion: 1 chat on Sat 10 Apr", self.req("/facebook")[1])
        self.later(days=65)
        self.assertIn("Ann Example", self.req("/chats")[1])

    def test_manage_from_any_device(self):
        """Railway only. Off by default, and --lan does not turn it on."""
        self.connect()
        here = {"Host": "100.64.0.9:8020"}
        ok = {**here, "Origin": "http://100.64.0.9:8020"}
        delete = (self.url() + "/delete", {"upto": self.fb.chats[F.slug("c1")]["msgs"][-1]["id"]})
        self.assertEqual(self.req(*delete, **ok)[0], 403)
        self.post("/facebook", do="lan")  # a saved "off" from before
        self.app.anywhere = True
        self.assertEqual(self.req("/facebook", {"do": "lan", "lan": "1"}, **ok)[0], 403)
        self.assertFalse(self.fb.state["lan"])
        self.assertIn(SECRET, self.req("/chats", **here)[1])
        self.assertNotIn('name="lan"', self.req("/facebook", **here)[1])
        self.app.anywhere = False
        self.assertIn("turned off on phones", self.req("/chats", **here)[1])
        self.app.anywhere = True
        for path, form in (delete, ("/facebook/key", {"key": KEY}), ("/facebook/disconnect", {"chats": "keep"})):
            for headers in (here, {**here, "Origin": "http://evil.example"}, {"Host": "levain.example", "Origin": "http://levain.example"}):
                self.assertEqual(self.req(path, form, **headers)[0], 403, (path, headers))
        self.assertTrue(self.fb.chats and self.fb.key())
        for path in ("/facebook", "/facebook/setup/3", "/facebook/delete", "/facebook/disconnect", "/chats", self.url(), self.url() + "/delete", "/facebook/setup/5"):
            html = self.req(path, **here)[1]
            self.assertNotRegex(html, "on the computer|[Tt]his computer|Wi-Fi", path)
        self.assertEqual(self.req("/facebook/key", {"key": KEY}, **ok)[0], 200)
        self.req(*delete, **ok)
        self.assertEqual(self.fb.chats, {})

    def test_undo_or_a_new_message_restarts_the_90_days(self):
        self.connect()
        self.post(self.url(), do="done")
        self.later(days=80)
        self.post(self.url(), do="undone")
        self.later(days=80)
        self.fb.tick()
        self.assertTrue(self.fb.chats)
        self.post(self.url(), do="done")
        self.later(days=89)
        self.face.say("c1", "Mali Example", "day 89", self.t())
        self.fb.tick()
        self.later(days=5)
        self.fb.tick()
        self.assertTrue(self.fb.chats)

    def test_ac10_11_works_at_the_next_start_without_a_connection(self):
        self.connect()
        self.post(self.url(), do="done")
        self.post("/facebook/disconnect", chats="keep")
        self.later(days=120)
        app = self.reopen()
        app.fb.tick()
        self.assertEqual(app.fb.chats, {})
        self.assertNotIn(SECRET.encode(), self.files())

    # ---- the book ----

    def test_upgrade_from_version_11(self):
        path = self.app.book.parent / "old.db"
        with patch.object(db, "VERSION", 11):
            db.init(path)
        con = db.connect(path)
        con.execute("INSERT INTO customer (name, created_at) VALUES ('Ann', '2027-01-01')")
        con.commit()
        con.close()
        db.init(path)
        con = sqlite3.connect(path)
        self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0], db.VERSION)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM customer").fetchone()[0], 1)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM fb_chat").fetchone()[0], 0)
        con.close()

    def test_the_app_only_ever_reads(self):
        """No POST to Facebook anywhere in the code."""
        source = Path(F.__file__).read_text(encoding="utf-8")
        self.assertNotRegex(source, r"method=|data=|\.data\b")
        self.assertTrue(B.ASK["th"] and O.CHANNELS["facebook"])


if __name__ == "__main__":
    unittest.main()
