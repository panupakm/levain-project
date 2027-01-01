"""Packing, handing over, labels and the shop address."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bakery import db, orders as O, packing as K, status as T
from tests import test_orders
from tests.test_slice_a import Web as WebBase, at


class Packing(unittest.TestCase):
    setUp, form, save, cyc = (getattr(test_orders.Orders, n) for n in ("setUp", "form", "save", "cyc"))

    def tick(self, oid, what, value="1"):
        K.save(self.con, self.cyc()["id"], oid, what, value)

    def row(self, oid):
        return next(r for r in K.rows(self.con, self.cyc()["id"]) if r["id"] == oid)

    def test_ticks_and_status(self):
        a, b = self.save(country=2), self.save(cheese=1)
        self.tick(a, "packed")
        self.assertTrue(self.row(a)["packed_at"])
        self.tick(b, "sent")
        self.assertTrue(self.row(b)["packed_at"])  # sent means packed
        self.assertEqual(T.now(self.con, self.cyc())[0], "delivery")
        with self.assertRaises(db.BookError):
            self.tick(b, "packed", "0")
        self.tick(a, "sent")
        self.assertEqual(T.now(self.con, self.cyc())[0], "completed")
        self.tick(a, "sent", "0")
        with at("2027-01-25T10:00:00"):
            self.assertEqual(T.now(self.con, self.cyc())[0], "delivery")  # one box is still here

    def test_changed_order_is_checked_again(self):
        a = self.save(country=2)
        self.tick(a, "packed")
        self.save(country=2, notes="ring the bell", oid=a)
        self.assertTrue(self.row(a)["packed_at"])
        self.save(country=3, oid=a)
        self.assertEqual((self.row(a)["packed_at"], self.row(a)["recheck"]), (None, 1))
        self.tick(a, "packed")
        self.assertEqual(self.row(a)["recheck"], 0)
        self.tick(a, "sent")
        self.save(country=4, oid=a)
        self.assertTrue(self.row(a)["sent_at"])

    def test_only_confirmed_orders_and_tracking(self):
        a = self.save(country=1)
        for what in ("tracking", "zzz"):
            with self.assertRaises(db.BookError):
                self.tick(a, what)
        O.cancel(self.con, a)
        with self.assertRaises(db.BookError):
            self.tick(a, "packed")

    def test_version_10_book_upgrades(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data" / "bakery.db"
            with patch.object(db, "VERSION", 10):
                db.init(path)
            db.migrate(path)
            con = sqlite3.connect(path)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM packing").fetchone()[0], 0)
            con.close()


class Screens(WebBase):
    def fill(self):
        self.req("/customers/new", {"name": "คุณพลอย <b>", "phone": "0812345678"})
        base = {"channel": "line", "delivery_date": "2099-01-03"}
        self.req("/customers/1/order", {**base, "token": "a", "q_country": "2", "q_cheese": "1", "delivery_type": "flash", "address": "12/3 วัฒนา"})
        self.req("/customers/1/order", {**base, "token": "b", "q_country": "1", "delivery_type": "pickup"})

    def test_sheet_saves(self):
        self.fill()
        self.assertIn("Packed 0 of 2 orders", self.req("/cycle/1/delivery")[1])
        code, html = self.req("/cycle/1/delivery", {"order": "1", "what": "actual", "value": "TH123"})
        self.assertEqual(code, 200)
        self.assertIn('value="TH123"', html)
        html = self.req("/cycle/1/delivery", {"order": "1", "what": "packed", "value": "1"})[1]
        self.assertIn("Packed 1 of 2 orders", html)
        self.assertIn("Still to pack: 1 Country loaf.", html)
        self.assertEqual(self.req("/cycle/1/delivery", {"order": "9", "what": "packed", "value": "1"})[0], 400)
        self.assertEqual(self.req("/cycle/1/delivery", {"order": "x"})[0], 404)

    def test_loaf_labels(self):
        self.fill()
        html = self.req("/cycle/1/labels")[1]
        self.assertEqual(html.count('<div class="label">'), 4)
        self.assertIn("คุณพลอย &lt;b&gt;", html)
        self.assertIn("loaf 3 of 3", html)
        self.assertEqual(self.req("/cycle/1/labels/2")[1].count('<div class="label">'), 1)
        self.assertEqual(self.req("/cycle/1/labels/9")[0], 404)
        self.req("/cycle/1/delivery", {"order": "1", "what": "sent", "value": "1"})
        self.assertEqual(self.req("/cycle/1/labels")[1].count('<div class="label">'), 1)

    def test_address_labels_with_and_without_shop(self):
        self.fill()
        self.assertIn("not entered yet", self.req("/cycle/1/addresses")[1])
        self.assertEqual(self.req("/cycle/1/shop", {"name": "Shop", "address": ""})[0], 400)
        html = self.req("/cycle/1/shop", {"name": "ร้านขนมปัง", "phone": "0899999999", "address": "99 Ari"})[1]
        self.assertEqual(html.count('class="label box"'), 1)  # pick up has none
        for text in ("12/3 วัฒนา", "0812345678", "ร้านขนมปัง", "99 Ari", "0899999999"):
            self.assertIn(text, html)
        for path in ("/cycle/1/addresses/plain", "/cycle/1/addresses/1/plain"):
            html = self.req(path)[1]
            self.assertIn("12/3 วัฒนา", html)
            self.assertNotIn("99 Ari", html)
        self.assertEqual(self.req("/shop")[0], 200)
