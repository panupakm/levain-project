"""R11: replying from the app, and which message belongs to which order. Nothing here reaches the internet."""
import json
import socket
import threading
import unittest
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

from bakery import db, facebook as F, facebook_screens as B, matching as M, orders as O, questions as A
from tests import test_facebook
from tests.fake_facebook import KEY, PAGE

WHO = "Mali Example"


class Messenger(test_facebook.Facebook):
    for _n in [n for n in dir(test_facebook.Facebook) if n.startswith("test_")]:
        locals()[_n] = None
    del _n

    def setUp(self):
        super().setUp()
        self.n = 0
        self.base = f"http://127.0.0.1:{self.srv.server_port}"

    def chat(self):
        return self.fb.chats[F.slug("c1")]

    def says(self, text, minutes=5, me=False, **more):
        self.later(minutes=minutes)
        self.face.say("c1", WHO, text, self.t(-1), me=me, **more)
        self.fb.tick()

    def order_(self, day="2027-01-17", **more):
        """Saves an order from the chat; returns the page that follows."""
        self.n += 1
        bake = str(O.bake_day(date.fromisoformat(day)))
        row = self.book("SELECT id FROM bake_cycle WHERE bake_date=?", bake)
        if not self.book("SELECT 1 FROM fb_chat WHERE customer_id IS NOT NULL"):
            self.post(self.url(), do="add", name="Mali")
        return self.post(self.url(), **{"bake": str(row[0][0]) if row else "new", "new_bake": bake, "delivery_date": day, "q_country": "1",
                                        "delivery_type": "pickup", "token": f"tok{self.n}", **more})[1]

    def where(self):
        """{text: order number, "?", "x", None or "-"}"""
        names = {r[1]: r[0] for r in self.book('SELECT id, token FROM "order"')}
        return {m["text"]: names.get(m.get("to"), m.get("to")) for m in self.chat()["msgs"]}

    def raw(self, path, form, **headers):
        return self.req(path, form, **headers)

    def send(self, text="Yes, after 5 is fine.", token="t1", **headers):
        code, body = self.raw(self.url() + "/send", {"text": text, "token": token}, **{"Origin": self.base, **headers})
        return json.loads(body)["reply"] if code == 200 else code

    def ids(self, *texts):
        return {"m_" + B.hashed(m): "1" for m in self.chat()["msgs"] if m["text"] in texts}

    # ---- matching ----

    def test_ac11_13_every_example(self):
        self.connect()
        looks = lambda t: M.looks_like_order({"me": False, "text": t})
        for text in ("Order sourdough", "สั่งซาวโดว์ · Order sourdough", "สั่งซาวโดว์", "2 country please", "I'd like 1 more cheese", "ขอเพิ่มมิกซ์ชีสอีก ๑ ก้อน", "คันทรีสองก้อนค่ะ",
                     "two multi grain", "one cranberry", "แครนเบอร์รี่ 3"):
            self.assertTrue(looks(text), text)
        for text in ("Hello", "Can you deliver after 5?", "#12 is the cheese one?", "Is the multi-grain vegan?", "When is the next batch?", "I can come at 5"):
            self.assertFalse(looks(text), text)
        self.says("2 country please")
        self.assertIn("Looks like an order", self.req(self.url())[1])
        self.assertIn("Looks like an order", self.req("/chats")[1])
        self.assertNotIn("Which order?", self.req(self.url())[1])
        self.order_()
        self.assertEqual(self.where(), {test_facebook.SECRET: 1, "2 country please": 1})
        self.says("Can you deliver after 5?")
        self.says("I'd like 1 more cheese")
        self.assertEqual((self.where()["Can you deliver after 5?"], self.where()["I'd like 1 more cheese"]), (1, "?"))
        self.assertIn("Levain could not tell. Choose one for this message.", self.req(self.url())[1])
        self.assertIn("Which order?", self.req("/chats")[1])
        self.order_("2027-01-23")
        self.assertEqual(self.where()["I'd like 1 more cheese"], 2)  # it had no order yet
        self.says("Is it ready?")
        self.says("I can come now")
        self.says("#2 please leave at the gate, and 1 cheese")
        self.says("#1 or #2?")
        self.says("#99")
        w = self.where()
        self.assertEqual([w[t] for t in ("Is it ready?", "I can come now", "#2 please leave at the gate, and 1 cheese", "#1 or #2?", "#99")], ["?", "?", 2, "?", "?"])
        html = self.req(self.url())[1]
        self.assertEqual(html.count("<h3>Which order?"), 2)  # once for each run, not for each message
        self.assertIn("these 2 messages", html)
        self.assertIn("Orders: #1, #2", self.req("/chats")[1])

    def test_an_old_order_collects_nothing(self):
        self.connect()
        self.order_()
        for day, want in ((20, 1), (21, None)):  # three days after delivery on 17 January, and one more
            self.time = self.time.replace(day=day)
            self.says(f"Hello {day}")
            self.assertEqual(self.where()[f"Hello {day}"], want)
        html = self.req(self.url())[1]
        self.assertNotIn('class="gh"', html)
        self.assertNotIn("Orders in this chat", html)

    def test_matching_never_changes_an_order(self):
        """Whatever Levain or the owner links, right or wrong, the order itself stays as it was."""
        self.connect()
        self.order_()
        saved = lambda: [[tuple(r) for r in self.book(f'SELECT * FROM {t}')] for t in ('"order"', "order_line", "bake_cycle")]
        before = saved()
        self.assertTrue(before[0] and before[1])
        self.says("Hello")  # about nothing, but the only open order takes it
        self.says("#1 make it 5 cheese and cancel the country")  # names the order, and would change it if Levain obeyed
        self.says("I'd like 1 more cheese")
        w = self.where()
        self.assertEqual((w["Hello"], w["#1 make it 5 cheese and cancel the country"], w["I'd like 1 more cheese"]), (1, 1, "?"))
        self.assertEqual(saved(), before)
        self.post(self.url(), do="move", to="1", **self.ids("I'd like 1 more cheese"))
        self.assertEqual(self.where()["I'd like 1 more cheese"], 1)
        self.assertEqual(saved(), before)
        self.post(self.url(), do="move", to="x", **self.ids("Hello"))
        self.assertEqual(self.where()["Hello"], "x")
        self.assertEqual(saved(), before)

    def test_shop_messages_follow_the_one_before(self):
        self.connect()
        self.order_()
        self.order_("2027-01-23")
        self.says("Is it ready?")
        self.says("Yes", me=True)
        self.says("#1 thanks")
        self.says("You are welcome, 2 country", me=True)
        w = self.where()
        self.assertEqual((w["Yes"], w["You are welcome, 2 country"]), ("?", 1))
        self.post(self.url(), do="move", to="2", **self.ids("Is it ready?", "Yes"))
        self.assertEqual(self.where()["Yes"], 2)

    def test_a_reply_to_a_message_goes_with_it(self):
        self.connect()
        self.order_()
        self.order_("2027-01-23")
        self.says("#2 leave at the gate")
        mid = self.chat()["msgs"][-1]["id"]
        self.says("And 1 cheese", reply_to={"mid": mid})
        self.assertEqual(self.where()["And 1 cheese"], 2)
        self.face.refuse = "reply_to"  # Facebook may not offer it
        self.says("Is it ready?")
        self.assertEqual(self.where()["Is it ready?"], "?")
        self.assertFalse(self.fb.replies_to)
        self.assertIsNone(self.fb.state["trouble"])

    def test_ac11_16_a_choice_stays_and_can_be_undone(self):
        self.connect()
        self.order_()
        self.order_("2027-01-23")
        self.says("Is it ready?")
        self.says("I can come now")
        two = self.ids("Is it ready?", "I can come now")
        before = self.book('SELECT * FROM order_line')
        html = self.post(self.url(), do="move", to="2", **two)[1]
        self.assertIn("Linked to #2. The order itself has not changed.", html)
        self.assertEqual([tuple(r) for r in before], [tuple(r) for r in self.book('SELECT * FROM order_line')])  # AC11.17
        self.post(self.url(), do="unmove")
        self.assertEqual(self.where()["Is it ready?"], "?")
        self.post(self.url(), do="move", to="x", **self.ids("Is it ready?"))
        self.assertIn("Marked as not about an order.", self.req(self.url())[1])
        self.says("more")
        self.app = self.reopen()
        self.assertEqual(json.loads((self.fb.dir / f"chat-{F.slug('c1')}.json").read_text())["msgs"][1]["to"], "x")
        self.assertIn("Tick at least one message.", self.post(self.url(), do="move", to="2")[1])
        self.assertIn("Choose where to move them.", self.post(self.url(), do="move", **two)[1])
        self.assertIn("no longer in this chat", self.post(self.url(), do="move", to="77", **two)[1])

    def test_new_order_for_chosen_messages(self):
        self.connect()
        self.order_()
        self.order_("2027-01-23")
        self.says("Is it ready?")
        self.says("I'd like 1 more cheese")
        html = self.post(self.url(), do="move", to="new", **self.ids("I'd like 1 more cheese"))[1]
        self.assertIn("Save the new order to link this message to it.", html)
        chosen = B.hashed(self.chat()["msgs"][-1])
        self.assertIn(f'name="for" value="{chosen}"', html)
        self.assertEqual(self.where()["I'd like 1 more cheese"], "?")  # leaving the form loses nothing
        self.order_("2027-01-30", **{"for": chosen})
        self.assertEqual((self.where()["I'd like 1 more cheese"], self.where()["Is it ready?"]), (3, "?"))

    def test_ac11_18_cancel_change_customer_and_restore(self):
        self.connect()
        self.order_()
        self.app.backups.write(self.time.date())
        self.says("first")
        self.order_("2027-01-23")
        self.says("#2 second")
        self.post("/orders/1", cancel="1")
        html = self.req(self.url())[1]
        self.assertNotIn("Order #1", html)
        self.assertIn(">first<", html)
        self.assertEqual(html.count("Which order?"), 0)
        self.assertIn(">Move these messages</", html)  # no heading above them, so the button says what it moves
        self.order_("2027-01-30")
        self.assertNotIn(self.where()["first"], (2, 3))  # not moved to another order
        self.post(self.url(), do="add", name="Ann")
        self.assertNotIn("Orders in this chat", self.req(self.url())[1])
        self.assertNotIn("#2 second", self.req("/orders/2")[1])
        self.post(self.url(), do="link", use="1")
        name = self.app.backups.daily()[0].name
        self.post(f"/backup/restore/{name}", sure="yes")
        self.assertEqual(self.book('SELECT COUNT(*) FROM "order"')[0][0], 1)
        self.order_("2027-02-06")  # takes number 2 again
        self.assertEqual(self.book('SELECT MAX(id) FROM "order"')[0][0], 2)
        page = self.req("/orders/2")[1]
        self.assertNotIn("#2 second", page)

    def test_ac11_20_numbers(self):
        self.connect()
        html = self.order_()
        self.assertIn("Order #1 saved", html)
        self.assertIn("Thank you. Here is your order:\n\nOrder #1\nCountry loaf x 1\nDate", html)
        self.assertIn("ออเดอร์ #1\nคันทรีโลฟ x 1\n", self.post(self.url() + "/saved/1", do="lang", lang="th")[1])
        self.assertIn("Order #1 for Mali", self.req("/orders/1")[1])
        for path in ("/cycle/1/orders", "/customers/1", "/cycle/1/delivery", "/cycle/1/delete"):
            self.assertIn("#1", self.req(path)[1], path)
        self.post("/orders/1", cancel="1")
        self.assertIn("Order #1 for Mali", self.req("/orders/1")[1])

    def test_the_order_shows_its_messages(self):
        self.connect()
        self.order_()
        self.says("<b>leave at the gate</b>")
        html = self.req("/orders/1")[1]
        self.assertIn("Messages about this order", html)
        self.assertIn("&lt;b&gt;leave at the gate", html)
        self.fb.set(lan=False)
        self.assertNotIn("Messages about this order", self.app.handle("GET", "/orders/1", {})[1])  # as on a phone
        self.fb.set(lan=True)
        self.post(self.url() + "/delete", upto=self.chat()["msgs"][-1]["id"])
        self.assertIn("The messages were deleted from this app. The order stays.", self.req("/orders/1")[1])

    def test_a_chat_from_the_version_before(self):
        self.connect()
        self.order_()
        c = self.chat()
        for m in c["msgs"]:
            del m["to"]
        c["msgs"].append({"id": "x1", "t": self.t(9), "me": False, "text": "later", "kind": "text"})
        self.fb.save_chat(c)
        self.later(minutes=10)
        self.fb = self.reopen().fb
        self.assertEqual(self.where(), {test_facebook.SECRET: 1, "later": 1})

    def test_upgrade_keeps_the_linked_order(self):
        self.connect()
        self.order_()
        con = db.connect(self.app.book)
        con.executescript("ALTER TABLE fb_chat ADD COLUMN order_id INTEGER; UPDATE fb_chat SET order_id=1; DROP TABLE fb_chat_order; ALTER TABLE customer DROP COLUMN nickname; PRAGMA user_version = 12;")
        con.close()
        db.migrate(self.app.book)
        self.assertEqual([tuple(r) for r in self.book("SELECT * FROM fb_chat_order")], [("c1", 1)])
        self.assertFalse(self.book("PRAGMA foreign_key_check"))
        self.assertNotIn("order_id", [r[1] for r in self.book("PRAGMA table_info(fb_chat)")])

    # ---- replying ----

    def test_ac11_5_and_9_send_once(self):
        self.connect()
        self.order_()
        self.assertEqual(self.face.sent, [])  # saving, and looking at the summary, send nothing
        r = self.send()
        self.assertEqual((r["state"], self.face.sent), ("ok", [("pc1", "Yes, after 5 is fine.")]))
        self.assertIn("Sent at", r["note"])
        self.assertEqual(self.send()["state"], "ok")  # pressed twice
        self.assertEqual(len(self.face.sent), 1)
        self.says("thanks")
        html = self.req(self.url())[1]
        self.assertEqual(html.count("</small>Yes, after 5 is fine."), 1)  # Facebook's copy is the same message
        self.assertIn(". Sent</small>", html)
        self.assertEqual(self.where()["Yes, after 5 is fine."], 1)
        self.assertEqual(self.chat()["draft"], "")

    def test_sent_message_under_another_id(self):
        self.connect()
        self.face.arrives = False
        self.send()
        self.face.say("c1", WHO, "Yes,  after 5 is fine.", self.t(0), "other-id", me=True)
        self.says("thanks")
        self.assertEqual([m["id"] for m in self.chat()["msgs"]].count("other-id"), 1)
        self.assertEqual(len(self.chat()["msgs"]), 3)

    def test_ac11_10_refusals_keep_the_text(self):
        self.connect()
        for kind, want in (("person", "cannot reach this person"), ("slow", "slow down"), ("offline", "no internet"), ("other", "refused this message"),
                           ("rejected", "no longer accepts the key"), ("perm", "Meta does not let Levain reply")):
            self.face.answer = F.Trouble(kind, 5)
            r = self.send("keep me", kind)
            self.assertIn(want, r["note"])
            self.assertNotEqual(r["state"], "ok")
            html = self.req(self.url())[1]
            self.assertIn("keep me</textarea>", html)
            self.assertNotIn(". Sent</small>", html)
            self.assertEqual(len(self.chat()["msgs"]), 1)
            self.fb.set(slow_until=0, trouble=None)
        self.face.answer = None
        sent = len(self.face.sent)
        html = self.req(self.url())[1]
        self.assertIn('id="copyreply"', html)
        self.assertNotIn('id="send"', html)
        self.assertEqual(self.send("again", "z")["mode"], "meta")  # Meta said no for good
        self.assertEqual(len(self.face.sent), sent)
        self.fb.set(no_send=False)
        self.assertIn("longer than 2,000", self.send("x" * 2001, "long")["note"])
        self.assertEqual(self.send("  ", "blank")["state"], "long")
        self.assertEqual(len(self.face.sent), sent)

    def look(self, **form):
        return json.loads(self.raw("/facebook/live", {"chat": F.slug("c1"), "token": "t1", **form})[1])["reply"]

    def test_a_refused_message_can_be_changed_and_sent(self):
        self.connect()
        self.face.answer = F.Trouble("other")
        r = self.send("bad text")
        self.assertIn("Change it and try again", r["note"])
        self.assertNotIn('id="send"', r["acts"])
        self.assertNotIn('id="send"', self.look(draft="bad text")["acts"])  # the same text stays refused
        self.assertIn('id="send"', self.look(draft="better text")["acts"])
        self.send("bad summary", "t2")
        self.assertIn('id="send"', self.look(edited="better summary")["acts"])
        self.send("bad text", "t3")
        self.says("Hello?")
        r = self.look()
        self.assertEqual((r["state"], r["note"]), ("", ""))
        self.assertIn('id="send"', r["acts"])
        self.assertEqual(self.chat()["draft"], "bad text")
        self.face.answer = None
        self.assertEqual(self.send("better text", "t4")["state"], "ok")

    def test_open_messenger_shows_once(self):
        self.connect()
        for kind in (None, "other", "person", "late", "perm"):
            if kind:
                self.face.answer = F.Trouble(kind)
                self.send("text", kind)
            html = self.req(self.url())[1]
            shown = html.count(">Open Messenger ") - html.count('id="inbox" hidden')
            self.assertEqual(shown, 1, kind)

    def test_a_summary_sent_on_an_earlier_day(self):
        self.connect()
        self.order_()
        saved = self.url() + "/saved/1"
        self.assertIn("Nothing has been sent yet.", self.req(saved)[1])
        self.assertEqual(self.send("Order #1\nCountry loaf x 1")["state"], "ok")
        at = self.time
        self.assertIn(f"You already sent a summary of this order at {at:%H:%M}. Pressing Send sends another one.", self.req(saved)[1])
        self.later(hours=20)
        self.assertNotEqual(self.time.date(), at.date())
        self.says("Thank you")
        self.assertRegex(self.req(saved)[1], rf"You already sent a summary of this order on [^<]*\b{at.day}\b[^<]* at {at:%H:%M}\. Pressing Send sends another one\.")
        self.later(hours=25)  # Send is not offered now, so the page does not speak of pressing it
        html = self.req(saved)[1]
        self.assertIn("You already sent a summary of this order on ", html)
        self.assertNotIn("Pressing Send", html)

    def test_facebook_ends_the_24_hours_first(self):
        self.connect()
        self.face.answer = F.Trouble("late")
        for r in (self.send(), self.look()):
            self.assertEqual(r["mode"], "late")
            self.assertIn("24-hour limit has passed", r["note"])
            self.assertIn('id="copyreply"', r["acts"])
            self.assertNotIn('id="send"', r["acts"])
        self.says("Hello again")
        self.assertIn('id="send"', self.look()["acts"])

    def test_our_clock_ends_the_24_hours_first(self):
        self.connect()
        self.later(hours=25)
        r = self.send()
        self.assertIn("Not sent: Facebook's 24-hour limit has passed", r["note"])
        self.assertIn('id="copyreply"', r["acts"])
        self.assertEqual(self.face.sent, [])
        self.says("Yes, after 5 is fine.", me=True)  # he pasted it in Messenger
        self.assertEqual(self.look()["note"], "")

    def test_a_new_key_ends_the_refusal_of_meta(self):
        self.connect()
        self.face.answer = F.Trouble("perm")
        self.assertEqual(self.send()["state"], "meta")
        self.fb.set(no_send=False)  # what connecting a new key does
        self.assertIn('id="send"', self.look()["acts"])

    def test_unknown_then_found(self):
        self.connect()
        self.face.answer = F.Trouble("unknown")
        r = self.send()
        self.assertEqual(r["state"], "unknown")
        self.assertIn("disabled", r["acts"])
        self.assertEqual(self.send("another", "t2")["state"], "unknown")  # locked while it is checked
        self.assertEqual(len(self.face.sent), 1)
        self.fb.tick()
        r = json.loads(self.raw("/facebook/live", {"chat": F.slug("c1"), "token": "t1"})[1])["reply"]
        self.assertEqual(r["state"], "ok")
        self.assertEqual(len(self.chat()["msgs"]), 2)

    def test_unknown_and_not_there(self):
        self.connect()
        self.face.answer, self.face.arrives = F.Trouble("unknown"), False
        self.send()
        for _ in range(3):
            self.fb.tick()
            self.later(seconds=11)
        self.assertEqual(self.chat()["out"]["state"], "lost")
        html = self.req(self.url())[1]
        self.assertIn("Probably not sent", html)
        self.assertIn("Send again", html)
        self.assertEqual(len(self.face.sent), 1)  # never by itself
        self.face.answer, self.face.arrives = None, True
        self.assertEqual(self.send()["state"], "ok")
        self.assertEqual(len(self.face.sent), 2)

    def test_stopped_while_sending(self):
        self.connect()
        c = self.chat()
        c["out"] = {"state": "sending", "token": "t1", "text": "hello", "at": F.now(), "checks": 0}
        self.fb.save_chat(c)
        self.fb = self.reopen().fb
        self.assertEqual(self.chat()["out"]["state"], "unknown")

    def test_ac11_8_the_24_hours(self):
        self.connect()
        self.assertIn("You can reply until 11:30 tomorrow. About 24 hours left.", self.req(self.url())[1])
        self.later(hours=22, minutes=50)
        self.assertRegex(self.req(self.url())[1], r'left soon">Reply by 11:30 today\. \d+ minutes left\.')
        self.later(hours=1)
        html = self.req(self.url())[1]
        self.assertIn("24-hour limit has passed, so Levain cannot send", html)
        self.assertIn('id="copyreply"', html)
        self.send()
        self.assertEqual(self.face.sent, [])

    def test_ac11_11_only_this_computer_sends(self):
        self.connect()
        path, form = self.url() + "/send", {"text": "hi", "token": "t"}
        self.assertEqual(self.raw(path, form)[0], 403)  # no Origin
        self.assertEqual(self.raw(path, form, Origin="https://example.com")[0], 403)
        self.assertEqual(self.raw(path, form, Origin="http://192.168.1.9", Host="192.168.1.9")[0], 403)
        self.assertEqual(self.raw(path, form, Origin=self.base, **{"X-Forwarded-For": "1.2.3.4"})[0], 403)
        self.app.anywhere = True
        self.assertEqual(self.raw(path, form, Origin=self.base)[0], 403)
        self.assertNotIn('id="send"', self.req(self.url())[1])
        self.app.anywhere = False
        with patch("bakery.web.on_this_computer", lambda *_: False):
            self.assertEqual(self.raw(path, form, Origin=self.base)[0], 403)
            html = self.req(self.url())[1]
            self.assertIn("To send from Levain, use the computer running it.", html)
            self.assertIn('id="copyreply"', html)
            self.assertNotIn('id="send"', html)
            self.assertEqual(self.req("/chats")[0], 200)
        self.assertEqual(self.face.sent, [])

    def test_ac11_12_text_stays_out_of_the_book_and_goes_with_the_chat(self):
        self.connect()
        self.raw("/facebook/live", {"chat": F.slug("c1"), "token": "t", "draft": "typed zebra77"})
        self.assertIn("typed zebra77</textarea>", self.req(self.url())[1])
        self.send("sent zebra78")
        self.raw("/facebook/live", {"chat": F.slug("c1"), "token": "t9", "draft": "typed zebra77"})
        self.app.backups.write(self.time.date())
        for p in [self.app.book, *self.app.backups.dir.glob("*.db")]:
            self.assertNotIn(b"zebra7", p.read_bytes())
        self.assertIn(b"zebra77", self.files())
        self.post(self.url() + "/delete", upto=self.chat()["msgs"][-1]["id"])
        self.assertNotIn(b"zebra7", self.files())
        self.says("new one")
        self.assertEqual([m["text"] for m in self.chat()["msgs"]], ["new one"])

    def test_ac11_7_checks_only_while_open(self):
        self.connect()
        self.later(minutes=6)
        self.fb.tick()
        calls = lambda: len(self.face.calls)
        n = calls()
        self.later(seconds=40)
        self.fb.tick()
        self.assertEqual(calls(), n)
        watch = lambda: self.raw("/facebook/live", {"chat": F.slug("c1"), "token": "t", "watching": "1"})
        watch()
        self.face.say("c1", WHO, "quick one", self.t())
        self.fb.tick()
        self.assertEqual((calls(), self.chat()["msgs"][-1]["text"]), (n + 1, "quick one"))
        self.later(seconds=10)
        watch()
        self.fb.tick()
        self.assertEqual(calls(), n + 1)  # not more often than every 30 seconds
        self.later(seconds=40)
        self.fb.tick()
        self.assertEqual(calls(), n + 1)  # the page stopped saying that it is open
        watch()
        self.face.fail = F.Trouble("slow", 9)
        self.fb.tick()
        self.assertEqual(calls(), n + 2)
        self.later(seconds=40)
        watch()
        self.fb.tick()
        self.assertEqual(calls(), n + 2)
        self.assertIn("Facebook asked us to slow down. New messages will be late, not lost.", self.req(self.url())[1])

    def test_ac11_6_quick_answers(self):
        self.connect()
        self.order_()
        html = self.req(self.url())[1]
        texts = json.loads(__import__("html").unescape(html.split('data-texts="')[1].split('"')[0]))
        self.assertEqual(list(texts["en"]), ["How to order", "Next batch", "Loaf types", "Summary of #1"])
        self.assertEqual(texts["en"]["Next batch"], "Next batch: Saturday 16 January.\nOrder by Thursday 14 January, 18:00.")
        self.assertEqual(texts["th"]["Next batch"], "รอบหน้า: วันเสาร์ที่ 16 มกราคมค่ะ\nสั่งได้ถึงวันพฤหัสบดีที่ 14 มกราคม 18:00 น.")
        self.assertIn("ออเดอร์ #1\n", texts["th"]["Summary of #1"])

    # ---- the real request, against a small server on this computer ----

    def test_what_the_answers_of_facebook_mean(self):
        say = {}

        class Meta(BaseHTTPRequestHandler):
            def do_POST(self):
                say["got"] = (self.path, self.headers["Authorization"], json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                code, body = say["answer"]
                if code:
                    self.send_response(code)
                    self.end_headers()
                    self.wfile.write(body.encode())

            def log_message(self, *a):
                pass

        server = HTTPServer(("127.0.0.1", 0), Meta)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        plain = lambda host, timeout, context: F.http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=timeout)
        error = lambda code, sub=0: json.dumps({"error": {"code": code, "error_subcode": sub}})
        with patch("bakery.facebook.http.client.HTTPSConnection", plain):
            say["answer"] = (200, '{"recipient_id": "1", "message_id": "m1"}')
            self.assertEqual(F.post(KEY, "900/messages", {"x": "ค่ะ"}), "m1")
            self.assertEqual(say["got"], ("/v27.0/900/messages", "Bearer " + KEY, {"x": "ค่ะ"}))
            for answer, kind in (((400, error(10)), "perm"), ((400, error(10, 2018278)), "late"), ((400, error(551)), "person"), ((400, error(200, 1545041)), "person"),
                                 ((400, error(190)), "rejected"), ((400, error(613)), "slow"), ((400, error(100)), "other"), ((500, "oops"), "unknown"), ((500, error(2)), "unknown"),
                                 ((200, "{}"), "unknown"), ((200, "not json"), "unknown"), ((0, ""), "unknown")):
                say["answer"] = answer
                with self.assertRaises(F.Trouble) as x:
                    F.post(KEY, "900/messages", {})
                self.assertEqual(x.exception.kind, kind, answer)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            closed = s.getsockname()[1]
        with patch("bakery.facebook.http.client.HTTPSConnection", lambda *a, **k: F.http.client.HTTPConnection("127.0.0.1", closed, timeout=2)):
            with self.assertRaises(F.Trouble) as x:
                F.post(KEY, "900/messages", {})
            self.assertEqual(x.exception.kind, "offline")

    # ---- questions in Messenger ----

    def test_questions_are_on_hold(self):
        self.connect()
        self.assertFalse(A.MAY_GO_LIVE)  # only the owner's OK changes this
        self.assertIn("Do not add these in Meta yet", self.req(A.AT)[1])
        for n in (1, 3, 4):
            html = self.req(f"{A.AT}/setup/{n}")[1]
            self.assertIn("Check the answers", html)
            self.assertNotIn("Continue</button>", html)
            self.assertNotIn("Step 1 of 4", html)
            self.assertNotIn("Finish later", html)
            self.assertNotIn("Create automation", html)
        self.post(f"{A.AT}/setup/4", do="next")
        self.assertIsNone(self.fb.state["faq"])

    def test_ac11_3_and_4_guide_and_reminder(self):
        self.connect()
        self.order_()
        with patch.object(A, "MAY_GO_LIVE", True):
            con = db.connect(self.app.book)
            now = A.answers(con)
            con.close()
            self.assertEqual(now[1], "รอบหน้า: วันเสาร์ที่ 16 มกราคมค่ะ\nสั่งได้ถึงวันพฤหัสบดีที่ 14 มกราคม 18:00 น.\n\nNext batch: Saturday 16 January.\nOrder by Thursday 14 January, 18:00.")
            self.post(f"{A.AT}/setup/1", do="next")
            self.post(f"{A.AT}/setup/2", do="next")
            shown = {f"a{i}": a.replace("\n", "\r\n") for i, a in enumerate(now)}
            self.assertIn("Add and tick all three first", self.post(f"{A.AT}/setup/3", do="next", t0="1", **shown)[1])
            self.post(f"{A.AT}/setup/3", do="later", t0="1", t1="1", **shown)
            self.assertIn(f"{A.AT}/setup/3", self.req(A.AT)[1])  # resumes there
            self.assertEqual(self.req(f"{A.AT}/setup/3")[1].count(" checked"), 2)
            self.post(f"{A.AT}/setup/3", do="next", t0="1", t1="1", t2="1", **shown)
            self.assertIn("Up to date when you last copied it", self.post(f"{A.AT}/setup/4", do="next")[1])
            self.assertNotIn("answer in Meta", self.req("/orders")[1])
            self.face.say("c1", WHO, A.QUESTIONS[0], self.t(0))
            self.face.say("c1", "x", now[0], self.t(0), me=True)
            self.says("2 country")
            self.assertIn(", automatic answer", self.req(self.url())[1])
            self.assertEqual(self.where()[now[0]], None)
            self.time = self.time.replace(day=14, hour=18)
            for path in ("/orders", "/chats"):
                self.assertIn("Meta keeps sending the old date, Saturday 16 January, until you replace it. No bake is open for orders now.", self.req(path)[1])
            html = self.req(A.AT)[1]
            self.assertIn("Out of date in Meta", html)
            self.assertIn("has just changed", self.post(A.AT, do="updated", i="1", text="old")[1])
            con = db.connect(self.app.book)
            text = A.answers(con)[1]
            con.close()
            self.assertIn("The next batch is not set yet.", text)
            self.assertNotIn("Out of date", self.post(A.AT, do="updated", i="1", text=text)[1])

    def test_an_automatic_answer_is_not_an_answer(self):
        self.connect()
        self.fb.set(faq={"answers": ["a", "b", "c d"], "on": [1, 1, 1]})
        self.req(self.url())
        self.later(minutes=5)
        self.face.say("c1", WHO, "What loaves do you have?", self.t(0))
        self.face.say("c1", WHO, "c  d", self.t(0), me=True)
        self.fb.tick()
        self.assertTrue(self.chat()["new"])


if __name__ == "__main__":
    unittest.main()
