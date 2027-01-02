"""Customer nicknames: where they show, where they never show, combining records, and the upgrade to book version 14."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bakery import db, orders as O, records as R
from bakery.backup import Backups
from tests import test_messenger, test_orders
from tests.test_slice_a import Web as WebBase


def dump(path):
    """Every row of every table, by column name."""
    con = db.connect(path)
    try:
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        return {t: sorted(([dict(r) for r in con.execute(f'SELECT * FROM "{t}"')]), key=repr) for t in tables}
    finally:
        con.close()


class Nickname(unittest.TestCase):
    setUp, form, save, cyc = (getattr(test_orders.Orders, n) for n in ("setUp", "form", "save", "cyc"))

    def add(self, **form):
        return O.add_customer(self.con, form)

    def nick(self, cid):
        c = O.customer(self.con, cid)
        return c["nickname"], c["notes"]

    def test_optional_and_shared(self):
        self.assertEqual(self.nick(self.ann), (None, None))
        a, b = self.add(name="มะลิ ตัวอย่าง", nickname="  พลอย  "), self.add(name="กานดา ตัวอย่าง", nickname="พลอย")  # no question asked
        self.assertEqual((self.nick(a)[0], self.nick(b)[0]), ("พลอย", "พลอย"))
        with self.assertRaises(db.BookError):
            self.add(name="", nickname="พลอย")
        self.assertEqual(O.matches(self.con, {"name": "พลอย", "nickname": "พลอย"}), [])

    def test_edit_and_clear(self):
        O.save_customer(self.con, self.ann, {"name": "Ann", "nickname": "Annie"})
        O.save_customer(self.con, self.ann, {"name": "Ann"})  # a page from before the upgrade
        self.assertEqual(self.nick(self.ann)[0], "Annie")
        O.save_customer(self.con, self.ann, {"name": "Ann", "nickname": " "})
        self.assertEqual(self.nick(self.ann)[0], None)

    def test_combine(self):
        for mine, theirs, kept, notes in (("Nok", "พลอย", "Nok", "Also called พลอย"), (None, "พลอย", "พลอย", None),
                                          ("Nok", None, "Nok", None), ("Nok", "nok", "Nok", None), (None, None, None, None)):
            with self.subTest(mine=mine, theirs=theirs):
                a, b = self.add(name="Same", nickname=mine or "", different="1"), self.add(name="Same", nickname=theirs or "", different="1")
                O.merge(self.con, a, b)
                self.assertEqual(self.nick(a), (kept, notes))

    def test_combine_keeps_both_notes(self):
        a, b = self.add(name="One", nickname="Nok"), self.add(name="Two", nickname="Ploy")
        O.save_customer(self.con, a, {"name": "One", "nickname": "Nok", "notes": "No nuts"})
        O.save_customer(self.con, b, {"name": "Two", "nickname": "Ploy", "notes": "Rings first"})
        O.merge(self.con, a, b)
        self.assertEqual(self.nick(a), ("Nok", "No nuts\nRings first\nAlso recorded as Two\nAlso called Ploy"))

    def test_same_person(self):
        self.add(use=str(self.ann), name="x", nickname="Annie")
        self.assertEqual(self.nick(self.ann), ("Annie", None))
        for _ in range(2):  # said once in the notes
            self.add(use=str(self.ann), name="x", nickname="Nan")
        self.assertEqual(self.nick(self.ann), ("Annie", "Also called Nan"))

    def old_book(self, path):
        with patch.object(db, "VERSION", 13):
            db.init(path)
            con = db.connect(path)
            with patch("bakery.orders.add_nickname"):
                cid = O.add_customer(con, {"name": "มะลิ ตัวอย่าง", "phone": "0800000000", "address": "99/9 ถนนตัวอย่าง"})
            con.execute("UPDATE customer SET notes='No nuts'")
            O.save_order(con, cid, self.form(country=2, delivery_type="flash", address="99/9 ถนนตัวอย่าง"))
            con.execute("INSERT INTO fb_chat (chat_id, customer_id) VALUES ('made-up', ?)", (cid,))
            con.execute("INSERT INTO fb_chat_order VALUES ('made-up', 1)")
            con.commit()
            con.close()

    def test_version_13_book_upgrades(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bakery.db"
            self.old_book(path)
            before = dump(path)
            self.assertNotIn("nickname", before["customer"][0])
            db.init(path)
            after = dump(path)
            self.assertEqual([c.pop("nickname") for c in after["customer"]], [None])
            self.assertEqual(after, before)
            copy, = (Path(tmp) / "backups").glob("before-upgrade-*.db")
            self.assertEqual(dump(copy), before)
            with patch.object(db, "VERSION", 13), self.assertRaises(db.BookError):
                db.init(path)  # an older app refuses it
            b = Backups(path)
            b.restore(copy.name)  # an old copy is brought up to date
            self.assertIsNone(dump(path)["customer"][0]["nickname"])
            self.assertEqual(R.cycle(db.connect(path), 1)["bake_date"], "2027-01-16")


class Screens(WebBase):
    for _n in [n for n in dir(WebBase) if n.startswith("test_")]:
        locals()[_n] = None
    del _n
    order = {"channel": "line", "delivery_date": "2099-01-03", "delivery_type": "flash", "address": "99/9 x", "q_country": "1", "token": "a"}

    def setUp(self):
        super().setUp()
        self.req("/customers/new", {"name": "มะลิ ตัวอย่าง", "nickname": "พลอย", "phone": "080 000 0000", "line": "mali_example"})
        self.req("/customers/new", {"name": "Ann", "nickname": "Annie <b>"})

    def test_lists_and_pages(self):
        for path in ("/customers", "/orders/new", "/customers/2/merge"):
            html = self.req(path)[1]
            self.assertIn('data-text="มะลิ ตัวอย่าง\nพลอย\n0800000000\nmali_example"', html)
            self.assertIn("<small>Nickname พลอย, 0800000000, LINE mali_example</small>", html)
        self.assertIn("<small>Nickname Annie &lt;b&gt;, no phone number</small>", self.req("/customers")[1])
        self.assertIn('</h1><p class="dim">Nickname พลอย</p>', self.req("/customers/1")[1])
        self.assertIn('<p class="dim">Nickname พลอย, 0800000000, LINE mali_example</p>', self.req("/customers/1/order")[1])
        self.assertIn("Nickname พลอย, 0800000000", self.req("/customers/2/merge/1")[1])
        code, html = self.req("/orders/new", {"name": "มะลิ ตัวอย่าง", "nickname": "Mali"})
        self.assertEqual(code, 400)
        self.assertIn("Nickname พลอย, 0800000000, LINE mali_example<br>Same name", html)
        self.assertIn('name="nickname" type="text" value="Mali"', html)  # what was typed stays

    def test_orders_and_packing_but_never_on_labels(self):
        self.req("/customers/1/order", self.order)
        for path in ("/cycle/1/orders", "/cycle/1/delivery"):
            self.assertIn("#1 มะลิ ตัวอย่าง (พลอย)</a>", self.req(path)[1])
        for path in ("/cycle/1/labels", "/cycle/1/labels/1", "/cycle/1/addresses", "/cycle/1/addresses/1", "/cycle/1/addresses/plain"):
            code, html = self.req(path)
            self.assertEqual(code, 200)
            self.assertIn("มะลิ ตัวอย่าง", html)
            self.assertNotIn("พลอย", html)

    def test_without_a_nickname_nothing_changes(self):
        self.req("/customers/new", {"name": "Somchai", "phone": "0800000001"})
        self.req("/customers/3/order", self.order)
        self.assertIn("#1 Somchai</a>", self.req("/cycle/1/orders")[1])
        self.assertNotIn('<p class="dim">Nickname', self.req("/customers/3")[1])


class InChats(test_messenger.Messenger):
    for _n in [n for n in dir(test_messenger.Messenger) if n.startswith("test_")]:
        locals()[_n] = None
    del _n

    def test_choose_add_and_never_send(self):
        self.connect()
        self.post("/customers/new", name="Mali Example", nickname="พลอย")
        html = self.req(self.url() + "?edit=1")[1]
        self.assertIn("Search by name, nickname, phone, LINE or Facebook name", html)
        self.assertIn('data-text="Mali Example\nพลอย"', html)
        self.assertIn("<small>Nickname พลอย, no phone number</small>", html)
        self.assertIn("Nickname พลอย, no phone number, Same name", html)
        self.assertIn(">Nickname (optional)</label>", html)
        self.post(self.url(), do="add", name="Mali", nickname="Ploy")
        self.assertEqual(self.book("SELECT nickname FROM customer WHERE name='Mali'"), [("Ploy",)])
        self.order_()
        oid = self.book('SELECT id FROM "order"')[0][0]
        for path in (self.url(), f"{self.url()}/saved/{oid}"):  # quick answers, both languages of the summary, the reply box
            code, html = self.req(path)
            self.assertEqual(code, 200)
            self.assertNotIn("Ploy", html)
        self.assertIn(f"#{oid} Mali (Ploy)</a>", self.req("/cycle/1/orders")[1])


if __name__ == "__main__":
    unittest.main()
