"""Customers, orders, and how orders fill the containers."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bakery import db, orders as O, records as R
from tests.test_slice_a import Web as WebBase, at

NOW = "2027-01-04T10:00:00"


class Orders(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "data" / "bakery.db"
        clock = at(NOW)
        clock.start()
        self.addCleanup(clock.stop)
        db.init(self.path)
        self.con = db.connect(self.path)
        self.addCleanup(self.con.close)
        self.ann = O.add_customer(self.con, {"name": "Ann", "phone": "081 234 5678", "line": "ann.b"})

    def form(self, day="2027-01-16", **items):
        extra = {k: items.pop(k) for k in ("delivery_type", "address", "wait", "token", "channel", "notes", "delivery_fee") if k in items}
        return {"channel": "line", "delivery_date": day, "delivery_type": "pickup", **extra, **{f"q_{s}": str(n) for s, n in items.items()}}

    def save(self, *a, oid=None, **k):
        return O.save_order(self.con, self.ann, self.form(*a, **k), oid)

    def plan(self, day="2027-01-16"):
        c = self.con.execute("SELECT * FROM bake_cycle WHERE bake_date=?", (day,)).fetchone()
        return {b["batch_no"]: (b["style"], b["loaves"]) for b in R.batches(self.con, c["id"])} if c else None

    def cyc(self, day="2027-01-16"):
        return self.con.execute("SELECT * FROM bake_cycle WHERE bake_date=?", (day,)).fetchone()

    def test_order_adds_the_bake_and_fills_containers(self):
        self.save(country=5, cheese=2)
        self.assertEqual(self.plan(), {1: ("country", 5), 2: ("cheese", 2)})
        self.save("2027-01-17", country=6)  # Sunday delivery comes from the same Saturday bake
        self.assertEqual(self.plan(), {1: ("country", 8), 2: ("cheese", 2), 3: ("country", 3)})
        self.save("2027-01-22", country=1)  # Friday still belongs to the Saturday before
        self.assertEqual(self.plan()[3], ("country", 4))
        self.save("2027-01-23", country=1)
        self.assertEqual(self.plan("2027-01-23"), {1: ("country", 1)})

    def test_required_fields(self):
        for bad in ({"channel": "fax"}, {"delivery_date": ""}, {"q_country": ""}, {"q_country": "x"}, {"delivery_type": ""}, {"delivery_type": "flash"}):
            with self.assertRaises(db.BookError, msg=bad):
                O.save_order(self.con, self.ann, {**self.form(country=1), **bad})
        with self.assertRaises(db.BookError):
            self.save("2027-01-01", country=1)

    def test_batch_rule(self):
        self.save(country=8, cranberry=8, multigrain=8)
        self.assertEqual(O.warnings(self.con, self.cyc()), [])
        self.save(cheese=2)
        text = " ".join(O.warnings(self.con, self.cyc()))
        self.assertIn("26 loaves ordered. The ideal is 24", text)
        self.assertNotIn("in the plan. The ideal", text)
        self.save(cheese=6)
        self.assertIn("32 loaves in the plan", " ".join(O.warnings(self.con, self.cyc())))
        with self.assertRaisesRegex(db.BookError, "33 loaves; the most is 32"):
            self.save(country=1)

    def test_one_type_per_container(self):
        self.save(country=9, cranberry=1, multigrain=1)
        before = self.plan()
        with self.assertRaisesRegex(db.BookError, "need 5 containers and there are 4"):
            self.save(cheese=1)
        oid = self.save(cheese=1, wait="1")
        self.assertEqual((O.order(self.con, oid)["status"], self.plan()), ("waiting", before))
        self.assertFalse(O.has_room(self.con, O.order(self.con, oid)))
        other = self.con.execute('SELECT MIN(id) FROM "order"').fetchone()[0]
        self.save(country=8, cranberry=1, multigrain=1, oid=other)
        self.assertTrue(O.has_room(self.con, O.order(self.con, oid)))
        self.save(cheese=1, oid=oid)
        self.assertEqual(O.order(self.con, oid)["status"], "confirmed")
        self.assertIn(("cheese", 1), self.plan().values())

    def test_hand_made_plan_is_covered_not_added_to(self):
        c = R.cycle(self.con, R.add_cycle(self.con, "2027-01-16"))
        R.save_plan(self.con, c, "19:00", {1: ("country", "8"), 2: ("cheese", "2")})
        oid = self.save(country=6)
        self.assertEqual(self.plan(), {1: ("country", 8), 2: ("cheese", 2)})
        O.cancel(self.con, oid)
        self.assertEqual(self.plan(), {1: ("country", 8), 2: ("cheese", 2)})
        oid = self.save(country=10)
        self.assertEqual(self.plan()[3], ("country", 2))
        O.cancel(self.con, oid)
        self.assertEqual(self.plan(), {1: ("country", 8), 2: ("cheese", 2)})
        self.assertEqual(self.cyc()["mix_start"], "19:00")

    def test_home_loaves_survive_a_cancellation(self):
        oid = self.save(country=4)
        R.save_plan(self.con, self.cyc(), "18:00", {1: ("country", "6")})
        O.cancel(self.con, oid)
        self.assertEqual(self.plan(), {1: ("country", 2)})

    def test_change_moves_loaves_between_types_and_bakes(self):
        oid = self.save(country=8)
        self.save(country=3, cheese=4, oid=oid)
        self.assertEqual(self.plan(), {1: ("country", 3), 2: ("cheese", 4)})
        self.save("2027-01-30", country=3, cheese=4, oid=oid)
        self.assertEqual((self.plan(), self.plan("2027-01-30")), ({}, {1: ("country", 3), 2: ("cheese", 4)}))
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM "order"').fetchone()[0], 1)

    def test_full_bake_can_swap_types(self):
        a = self.save(country=8)
        self.save(cranberry=8, multigrain=8, cheese=8)
        self.save(cranberry=8, oid=a)
        self.assertEqual(sorted(self.plan().values()), [("cheese", 8), ("cranberry", 8), ("cranberry", 8), ("multigrain", 8)])

    def test_trimmed_plan_does_not_block_other_changes(self):
        oid = self.save(country=8, notes="a")
        R.save_plan(self.con, self.cyc(), "18:00", {1: ("country", "5"), 2: ("cheese", "8"), 3: ("cheese", "8"), 4: ("cheese", "8")})
        self.assertIn("8 ordered but only 5", " ".join(O.warnings(self.con, self.cyc())))
        self.save(country=8, notes="b", oid=oid)
        self.save(cheese=2)
        self.assertEqual(self.plan()[1], ("country", 5))

    def test_locked_plan_is_left_alone(self):
        self.save(country=4)
        R.save_plan(self.con, self.cyc(), "18:00", {1: ("country", "6")})
        with at("2027-01-14T18:00:00"):
            oid = self.save(country=2)
            with self.assertRaisesRegex(db.BookError, r"locked on Thu 18:00.*Change the plan by hand first, or choose a later bake\.$"):
                self.save(country=1)
            O.cancel(self.con, oid)
            self.assertEqual(self.plan(), {1: ("country", 6)})
            self.assertEqual(O.suggest_delivery(self.con), "2027-01-23")
        with at("2027-01-18T10:00:00"):
            first = self.con.execute('SELECT MIN(id) FROM "order"').fetchone()[0]
            self.save(country=4, notes="left at the door", oid=first)
            with self.assertRaises(db.BookError):
                self.save(country=5, oid=first)

    def test_same_button_twice_is_one_order(self):
        self.assertEqual(self.save(country=1, token="t"), self.save(country=1, token="t"))
        self.assertEqual(self.plan(), {1: ("country", 1)})

    def test_order_keeps_its_address(self):
        oid = self.save(country=1, delivery_type="flash", address="12/3 ถนนสุขุมวิท\nกรุงเทพฯ")
        a = O.addresses(self.con, self.ann)[0]
        O.save_customer(self.con, self.ann, {"name": "Ann", f"a_{a['id']}": "9 New Road"})
        self.assertEqual(O.order(self.con, oid)["address"], "12/3 ถนนสุขุมวิท\nกรุงเทพฯ")
        self.assertEqual([x["address"] for x in O.addresses(self.con, self.ann)], ["9 New Road"])
        O.save_order(self.con, self.ann, {**self.form(country=2, delivery_type="flash"), "address_id": "keep"}, oid)
        self.assertIn("สุขุมวิท", O.order(self.con, oid)["address"])


class Customers(unittest.TestCase):
    """One person, one record."""
    setUp, form, save, plan = Orders.setUp, Orders.form, Orders.save, Orders.plan

    def test_phone_formats(self):
        for text in ("081-234-5678", "+66 81 234 5678", "66812345678", "0066812345678", "+66 (0)81 234 5678"):
            self.assertEqual(O.phone(text), "0812345678")
        self.assertEqual(O.phone("+66 2 123 4567"), "021234567")
        for bad in ("123", "call me"):
            with self.assertRaises(db.BookError):
                O.phone(bad)

    def test_same_phone_is_never_a_second_record(self):
        for extra in ({}, {"different": "1"}):
            with self.assertRaisesRegex(db.BookError, "already have"):
                O.add_customer(self.con, {"name": "Annie FB", "phone": "+66812345678", "facebook": "Annie B", **extra})
        same = O.add_customer(self.con, {"name": "Annie FB", "phone": "+66812345678", "facebook": "Annie B", "use": str(self.ann)})
        self.assertEqual((same, len(O.customers(self.con))), (self.ann, 1))
        self.assertEqual(O.contacts(self.con, self.ann)["facebook"][0]["value"], "Annie B")
        with self.assertRaises(sqlite3.IntegrityError):
            self.con.execute("INSERT INTO customer_contact (customer_id, kind, value) VALUES (?, 'phone', '0812345678')", (self.ann,))

    def test_same_display_name_asks_first(self):
        for f in ({"name": "x", "line": "ANN.B"}, {"name": "ann"}):
            with self.assertRaises(db.BookError):
                O.add_customer(self.con, f)
        self.assertNotEqual(O.add_customer(self.con, {"name": "ann", "different": "1"}), self.ann)

    def test_merge_keeps_everything(self):
        bob = O.add_customer(self.con, {"name": "Annie", "phone": "0899999999", "facebook": "Annie B", "address": "1 Road"})
        O.save_order(self.con, bob, self.form(country=2))
        self.save(cheese=1)
        O.merge(self.con, self.ann, bob)
        self.assertEqual([c["id"] for c in O.customers(self.con)], [self.ann])
        self.assertEqual([r["value"] for r in O.contacts(self.con, self.ann)["phone"]], ["0812345678", "0899999999"])
        self.assertEqual(O.addresses(self.con, self.ann)[0]["address"], "1 Road")
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM "order" WHERE customer_id=?', (self.ann,)).fetchone()[0], 2)
        self.assertEqual(self.plan(), {1: ("country", 2), 2: ("cheese", 1)})
        for pair in ((self.ann, self.ann), (self.ann, bob), (bob, self.ann)):
            with self.assertRaises(db.BookError):
                O.merge(self.con, *pair)

    def test_edit_cannot_take_another_phone(self):
        bob = O.add_customer(self.con, {"name": "Bob", "phone": "0899999999"})
        k = O.contacts(self.con, bob)["phone"][0]["id"]
        with self.assertRaisesRegex(db.BookError, "already belongs to Ann"):
            O.save_customer(self.con, bob, {"name": "Bob", f"k_{k}": "0812345678"})
        O.save_customer(self.con, bob, {"name": "Bob", f"k_{k}": ""})
        self.assertEqual(O.contacts(self.con, bob)["phone"], [])


class Money(unittest.TestCase):
    """Prices and delivery fees."""
    setUp, form, save = Orders.setUp, Orders.form, Orders.save
    PRICES = {"p_country": "250", "p_cranberry": "280", "p_multigrain": "280", "p_cheese": "300", "base": "60", "covers": "2", "extra": "20"}

    def money(self, oid):
        return O.money(self.con, O.order(self.con, oid))

    def test_total_has_the_fee_as_its_own_line(self):
        self.assertEqual(self.money(self.save(country=2, cranberry=1, multigrain=1, cheese=1)), (1320, 0, 1320))
        oid = self.save(country=1, delivery_type="flash", address="x")
        self.assertEqual(self.money(oid), (230, 50, 280))
        self.save(country=1, delivery_type="flash", address="x", delivery_fee="45", oid=oid)
        self.assertEqual(self.money(oid), (230, 45, 275))
        self.save(country=1, delivery_fee="45", oid=oid)  # now picked up
        self.assertEqual(self.money(oid), (230, 0, 230))
        for bad in ("-1", "4.5", "x"):
            with self.assertRaises(db.BookError):
                self.save(country=1, delivery_type="flash", address="x", delivery_fee=bad)

    def test_fee_follows_the_number_of_loaves(self):
        for loaves, fee in ((1, 50), (2, 50), (3, 65), (4, 80), (7, 125)):
            self.assertEqual(O.usual_fee(self.con, "flash", loaves), fee)
        for how in O.DELIVERY:  # counted over all loaf types together
            oid = self.save(country=2, cheese=1, delivery_type=how, address="x")
            self.assertEqual(self.money(oid)[1], 0 if how == "pickup" else None if how in O.BIKES else 65, how)
        for key in ("base", "covers", "extra"):
            with self.assertRaises(db.BookError):
                O.save_prices(self.con, {**self.PRICES, key: ""})
        with self.assertRaises(db.BookError):
            O.save_prices(self.con, {**self.PRICES, "covers": "0"})

    def test_bike_fee_is_pending_until_entered(self):
        bike = {"delivery_type": "grab", "address": "x"}
        oid = self.save(country=3, **bike)
        self.assertEqual(self.money(oid), (690, None, 690))
        self.save(country=3, delivery_fee="120", oid=oid, **bike)
        self.assertEqual(self.money(oid), (690, 120, 810))
        self.save(country=3, delivery_fee="", oid=oid, **bike)
        self.assertIsNone(self.money(oid)[1])
        with at("2027-02-01T10:00:00"):  # the fare can still be entered after the bake
            self.save(country=3, delivery_fee="90", oid=oid, **bike)
        self.assertEqual(self.money(oid), (690, 90, 780))
        self.save(country=3, delivery_type="flash", address="x", oid=oid)
        self.assertEqual(self.money(oid)[1], 65)

    def test_new_prices_leave_saved_orders_alone(self):
        oid = self.save(country=2)
        O.save_prices(self.con, self.PRICES)
        self.assertEqual(self.money(oid)[0], 460)
        self.save(country=3, cheese=1, oid=oid)
        self.assertEqual(self.money(oid)[0], 3 * 230 + 300)
        new = self.save(country=1, delivery_type="flash", address="x")
        self.assertEqual(self.money(new), (250, 60, 310))
        free = self.save(country=1, delivery_type="flash", address="x", delivery_fee="0")
        self.assertEqual(self.money(free)[1], 0)
        with self.assertRaisesRegex(db.BookError, "Mixed cheese: enter the price"):
            O.save_prices(self.con, {**self.PRICES, "p_cheese": ""})

    def test_past_order_can_still_get_its_fee(self):
        oid = self.save(country=1, delivery_type="flash", address="x")
        with at("2027-02-01T10:00:00"):
            self.save(country=1, delivery_type="flash", address="x", delivery_fee="70", oid=oid)
        self.assertEqual(self.money(oid), (230, 70, 300))


class Upgrade(unittest.TestCase):
    def test_version_7_orders_get_prices(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data" / "bakery.db"
            with patch("bakery.db.VERSION", 7):
                db.init(path)
            con = db.connect(path)
            con.execute("INSERT INTO bake_cycle VALUES (1,'2027-01-16','18:00','x')")
            con.execute("INSERT INTO customer VALUES (1,'Ann',NULL,NULL,'x')")
            for i, how in ((1, "pickup"), (2, "flash")):
                con.execute('INSERT INTO "order" VALUES (?,1,1,\'line\',\'2027-01-16\',?,NULL,NULL,NULL,\'confirmed\',?,\'x\',\'x\')', (i, how, str(i)))
                con.execute("INSERT INTO order_line VALUES (?,'cheese',2)", (i,))
            con.commit()
            db.init(path)
            self.assertEqual([O.money(con, O.order(con, i)) for i in (1, 2)], [(600, 0, 600), (600, 50, 650)])
            con.close()

    def test_version_8_fees_are_kept_or_filled(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data" / "bakery.db"
            with patch("bakery.db.VERSION", 8):
                db.init(path)
            con = db.connect(path)
            con.execute("INSERT INTO bake_cycle VALUES (1,'2027-01-16','18:00','x')")
            con.execute("INSERT INTO customer VALUES (1,'Ann',NULL,NULL,'x')")
            con.execute("INSERT INTO usual_fee VALUES ('flash',99)")
            for i, fee in ((1, None), (2, 70), (3, 0)):
                con.execute('INSERT INTO "order" VALUES (?,1,1,\'line\',\'2027-01-16\',\'flash\',\'home\',\'T1\',\'n\',\'confirmed\',?,\'c\',\'u\',?)', (i, str(i), fee))
                con.execute("INSERT INTO order_line VALUES (?,'cheese',4,300)", (i,))
            before = [tuple(r)[:13] for r in con.execute('SELECT * FROM "order"')]
            con.commit()
            db.init(path)
            self.assertEqual([O.order(con, i)["delivery_fee"] for i in (1, 2, 3)], [80, 70, 0])
            self.assertEqual([tuple(r)[:13] for r in con.execute('SELECT * FROM "order"')], before)
            con.execute("UPDATE \"order\" SET delivery_type='grab'")
            self.assertIn('REFERENCES "order"', con.execute("SELECT sql FROM sqlite_master WHERE name='order_line'").fetchone()[0])
            con.close()

    def test_version_9_orders_are_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data" / "bakery.db"
            with patch("bakery.db.VERSION", 9):
                db.init(path)
            con = db.connect(path)
            con.execute("INSERT INTO bake_cycle VALUES (1,'2027-01-16','18:00','x')")
            con.execute("INSERT INTO customer VALUES (1,'Ann',NULL,NULL,'x')")
            con.execute("INSERT INTO \"order\" VALUES (1,1,1,'line','2027-01-16','grab','home','T','n','confirmed','t','c','u',65)")
            con.execute("INSERT INTO order_line VALUES (1,'cheese',3,300)")
            con.commit()
            before = tuple(con.execute('SELECT * FROM "order"').fetchone())
            db.init(path)
            self.assertEqual(tuple(con.execute('SELECT * FROM "order"').fetchone()), before)
            con.execute('UPDATE "order" SET delivery_fee=NULL')
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute("UPDATE \"order\" SET delivery_type='flash'")
            con.close()

    def test_version_6_book_keeps_its_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data" / "bakery.db"
            with patch("bakery.db.VERSION", 6):
                db.init(path)
            con = db.connect(path)
            con.execute("INSERT INTO bake_cycle VALUES (1,'2027-01-16','18:00','x')")
            con.execute("INSERT INTO batch VALUES (1,1,'country',8)")
            con.commit()
            self.assertIsNone(db.counts(path)["orders"])
            db.init(path)
            self.assertEqual((db.counts(path)["orders"], db.counts(path)["customers"], db.counts(path)["cycles"]), (0, 0, 1))
            self.assertEqual(con.execute("SELECT loaves FROM batch").fetchone()[0], 8)
            con.close()


class Screens(WebBase):
    def test_search_covers_name_phone_line_and_facebook(self):
        self.req("/customers/new", {"name": "Ploy", "phone": "081 234 5678", "line": "ploy.s", "facebook": "P Sukjai"})
        for path in ("/customers", "/orders/new"):
            html = self.req(path)[1]
            self.assertIn("Search by name, nickname, phone, LINE or Facebook name", html)
            self.assertIn('data-text="Ploy\n0812345678\nploy.s\nP Sukjai"', html)

    def test_prices_and_fees_on_screen(self):
        self.req("/orders/new", {"name": "Ann", "phone": "0811111111"})
        order = {"channel": "line", "delivery_date": "2099-01-03", "delivery_type": "flash", "address": "x", "q_country": "5", "token": "a"}
        _, html = self.req("/customers/1/order", order)
        self.assertIn("Delivery 95<br><strong>1,245 THB</strong>", html)
        _, html = self.req("/orders/1", {**order, "delivery_type": "lineman", "tracking": "LM-1"})
        self.assertIn("Bike delivery (1)", html)
        self.assertIn("Bike: LINE MAN, LM-1", html)
        self.assertIn("Fee pending", html)
        self.assertIn("1 bike order has no delivery fee yet", html)
        self.assertIn('name="delivery_fee"', self.req("/orders/1")[1])
        self.assertNotIn('value="None"', self.req("/orders/1")[1])
        _, html = self.req("/orders/1", {**order, "delivery_fee": "60"})
        self.assertIn("Delivery 60<br><strong>1,210 THB</strong>", html)
        self.assertIn("loaves 1,150 + delivery 60 = <strong>1,210 THB</strong>", html)
        self.assertIn("1,210 THB", self.req("/customers/1")[1])
        self.assertIn('value="230"', self.req("/prices")[1])
        code, html = self.req("/prices", {**Money.PRICES, "p_country": "abc"})
        self.assertEqual((code, 'value="abc"' in html), (400, True))
        self.assertEqual(self.req("/prices", Money.PRICES)[0], 200)
        self.assertIn("250 THB each", self.req("/customers/1/order")[1])
        self.assertIn("230 THB each", self.req("/orders/1")[1])

    def test_order_from_start_to_handover(self):
        order = {"channel": "facebook", "delivery_date": "2099-01-03", "delivery_type": "jt", "address": "5 <b>Soi</b>", "q_country": "3", "token": "a"}
        code, html = self.req("/orders/new", {"name": "ป้า <i>", "phone": "0811111111", "facebook": "Pa"})
        self.assertEqual(code, 200)
        self.assertIn("Order for ป้า &lt;i&gt;", html)
        code, html = self.req("/customers/1/order", order)
        self.assertEqual(code, 200)
        self.assertIn("5 &lt;b&gt;Soi", html)
        self.assertIn("3 Country loaf", html)
        self.assertIn("J&amp;T, from FB Messenger", html)
        code, html = self.req("/orders/new", {"name": "Other", "phone": "+66811111111", "line": "pa"})
        self.assertEqual(code, 400)
        self.assertIn('name="use" value="1"', html)
        self.assertNotIn('name="different"', html)
        code, html = self.req("/customers/1/order", {**order, "q_country": "32", "token": "b"})
        self.assertEqual(code, 400)
        self.assertIn('name="wait"', html)
        self.assertIn('value="32"', html)
        code, html = self.req("/customers/1/order", {**order, "q_country": "32", "token": "b", "wait": "1"})
        self.assertIn("Waiting (1)", html)
        self.assertIn("1 order is waiting", self.req("/cycle/1")[1])
        _, html = self.req("/customers/1")
        self.assertIn("2 orders, 3 loaves confirmed", html)
        self.assertIn('<a href="/cycle/1/orders">Orders</a>', self.req("/orders/1")[1])
        self.assertIn("Cancelled (1)", self.req("/orders/1", {"cancel": "1"})[1])
        for path in ("/orders", "/customers", "/orders/new", "/customers/new", "/customers/1/merge"):
            self.assertEqual(self.req(path)[0], 200, path)
        for path in ("/orders/99", "/customers/99", "/customers/1/merge/1", "/customers/99/order"):
            self.assertEqual(self.req(path)[0], 404, path)
