"""The status of a bake cycle."""
import unittest

from bakery import orders as O, prep as P, records as R, status as T
from tests import test_orders
from tests.test_slice_a import Web as WebBase, at


class Status(unittest.TestCase):
    setUp, form, save, cyc = (getattr(test_orders.Orders, n) for n in ("setUp", "form", "save", "cyc"))

    def now(self):
        return T.now(self.con, self.cyc())[0]

    def test_follows_the_ticks(self):
        self.save(multigrain=8)  # two loads
        self.assertEqual(self.now(), "not_started")
        row = P.weights(self.con, self.cyc())["prep"]["groups"][0]
        P.set_weight(self.con, self.cyc(), row["batch"], row["rows"][0]["item"], "done", "", True)
        self.assertEqual(self.now(), "preparation")
        P.set_task(self.con, self.cyc(), "levain_refresh", True)
        self.assertEqual(self.now(), "dough")
        for key, want in (("bake-on", "baking"), ("bake1-out", "baking"), ("bake1-done", "baking"), ("bake2-out", "baking"), ("bake2-done", "delivery")):
            P.set_bake_step(self.con, self.cyc(), key, "done", "", True)
            self.assertEqual(self.now(), want, key)
        P.set_bake_step(self.con, self.cyc(), "bake2-done", "done", "", False)
        self.assertEqual(self.now(), "baking")

    def test_completed_after_the_last_delivery(self):
        self.save("2027-01-20", country=1)
        for when, want in (("2027-01-17", "not_started"), ("2027-01-18", "delivery"), ("2027-01-20", "delivery"), ("2027-01-21", "completed")):
            with at(when + "T10:00:00"):
                self.assertEqual(self.now(), want, when)

    def test_by_hand_only_moves_ahead(self):
        self.save(country=8)
        T.set_by_hand(self.con, self.cyc(), "dough")
        self.assertEqual(self.now(), "dough")
        P.set_bake_step(self.con, self.cyc(), "bake-on", "done", "", True)
        self.assertEqual(self.now(), "baking")  # the ticks went past it
        T.set_by_hand(self.con, self.cyc(), "preparation")
        self.assertIsNone(self.cyc()["status_by_hand"])
        T.set_by_hand(self.con, self.cyc(), "completed")
        self.assertEqual(self.now(), "completed")
        T.set_by_hand(self.con, self.cyc(), "")
        self.assertEqual(self.now(), "baking")


class Screens(WebBase):
    def test_status_on_screen(self):
        self.req("/", {"bake_date": "2099-01-03"})
        self.assertIn('<span class="stage not_started">Not started</span>', self.req("/")[1])
        code, html = self.req("/cycle/1/status", {"stage": "completed"})
        self.assertEqual(code, 200)
        self.assertIn("<li aria-current=step>Completed</li>", html)
        self.assertIn("Completed</span>", self.req("/")[1])
        self.assertEqual(self.req("/cycle/1/status", {"stage": "zzz"})[0], 400)
