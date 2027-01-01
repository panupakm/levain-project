"""Order form: choose a bake or create one, then the delivery date."""
import re
from bakery import db, orders as O
from tests import test_orders
from tests.test_slice_a import Web as WebBase, at


class Choice(test_orders.Orders):
    for _n in [n for n in dir(test_orders.Orders) if n.startswith("test_")]:
        locals()[_n] = None
    del _n

    def put(self, day, **f):
        return O.save_order(self.con, self.ann, {**self.form(day, country=1), **f})

    def test_existing_bake(self):
        self.put("2027-01-16")
        cid = str(self.cyc()["id"])
        o = self.put("2027-01-22", bake=cid, new_bake="2027-01-30")  # new_bake is ignored here
        self.assertEqual(str(O.order(self.con, o)["bake_cycle_id"]), cid)
        for day in ("2027-01-15", "2027-01-23"):
            with self.assertRaisesRegex(db.BookError, "from Sat 16 Jan 2027 to Fri 22 Jan 2027"):
                self.put(day, bake=cid)
        for bad in ("", "99", "x"):
            with self.assertRaisesRegex(db.BookError, "Choose a bake"):
                self.put("2027-01-16", bake=bad)

    def test_new_bake(self):
        with self.assertRaises(db.BookError):
            self.put("2027-01-24", bake="new", new_bake="2027-01-30")
        self.assertIsNone(self.cyc("2027-01-30"))
        for bad in ("", "2027-01-29"):
            with self.assertRaisesRegex(db.BookError, "Saturday of the new bake"):
                self.put("2027-01-30", bake="new", new_bake=bad)
        self.put("2027-01-31", bake="new", new_bake="2027-01-30")
        self.assertEqual(self.plan("2027-01-30"), {1: ("country", 1)})
        self.assertNotIn("2027-01-30", O.new_bake_days(self.con))

    def test_locked_saturday_is_not_offered(self):
        self.assertEqual(O.new_bake_days(self.con)[0], "2027-01-09")
        with at("2027-01-07T18:00:00"):
            self.assertEqual(O.new_bake_days(self.con)[0], "2027-01-16")


class Screen(WebBase):
    for _n in [n for n in dir(WebBase) if n.startswith("test_")]:
        locals()[_n] = None
    del _n

    def test_form(self):
        self.req("/orders/new", {"name": "Ann", "phone": "0811111111"})
        html = self.req("/customers/1/order")[1]
        self.assertIn("Create a new bake</option>", html)
        self.assertIn("customer gets the bread", html)
        self.assertNotRegex(html, r'name="delivery_date"[^>]* checked')
        self.assertEqual(len(re.findall(r'class="cal" data-bake="[^"]+">', html)), 1)
        sat = re.search(r'<option value="(\d{4}-[^"]+)" selected', html)[1]
        order = {"bake": "new", "new_bake": sat, "channel": "line", "delivery_date": sat, "delivery_type": "pickup", "q_country": "2", "token": "a"}
        code, html = self.req("/customers/1/order", {**order, "q_country": ""})
        self.assertEqual(code, 400)
        self.assertRegex(html, rf'value="{sat}"[^>]* checked')
        self.assertEqual(self.req("/customers/1/order", order)[0], 200)
        html = self.req("/orders/1")[1]
        self.assertRegex(html, r'<option value="\d+" data-day="' + sat + '" selected>[^<]*: 2 of 32 loaves ordered')
        self.assertRegex(html, rf'value="{sat}"[^>]* checked')
        with at("2099-01-01T10:00:00"):  # long over: only its own bake, and the date cannot change
            html = self.req("/orders/1")[1]
            self.assertNotIn("Create a new bake", html)
            self.assertEqual(html.count("data-text="), 7)
            self.assertEqual(len(re.findall(r'name="delivery_date"[^>]* disabled', html)), 6)
            self.assertEqual(self.req("/orders/1", {**order, "bake": "1", "notes": "late note"})[0], 200)
