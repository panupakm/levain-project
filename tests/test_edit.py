"""Saved data opens read-only; Edit opens it. New entries stay open."""
import re
from tests.test_slice_a import Web as WebBase


class Edit(WebBase):
    for _n in [n for n in dir(WebBase) if n.startswith("test_")]:
        locals()[_n] = None
    del _n

    def setUp(self):
        super().setUp()
        self.req("/orders/new", {"name": "Ann", "phone": "0811111111"})
        self.order = {"channel": "line", "delivery_date": "2099-01-03", "delivery_type": "pickup", "q_country": "2", "token": "a"}
        self.req("/customers/1/order", self.order)

    def test_saved_pages_open_read_only(self):
        self.req("/shop", {"name": "Shop", "phone": "0812345678", "address": "Ari"})
        for path in ("/orders/1", "/customers/1", "/prices", "/shop", "/durations", "/recipes/country", "/recipes/starter", "/cycle/1"):
            with self.subTest(path=path):
                html = self.req(path)[1]
                ro = re.search(r'<div class="ro"><fieldset disabled>(.*)</fieldset><p(?: class="save")?><a class="button" href="\?edit=1">Edit</a>', html, re.S)
                self.assertTrue(ro)
                self.assertNotIn("<button", ro[1])
                html = self.req(path + "?edit=1")[1]
                self.assertNotIn('class="ro"', html)
                self.assertIn('href="?">Cancel</a>', html)

    def test_new_entries_are_open(self):
        for path in ("/shop", "/customers/new", "/customers/1/order", "/cycle/1/quality"):
            self.assertNotIn('class="ro"', self.req(path)[1], path)
        self.req("/", {"bake_date": "2099-01-10"})
        self.assertNotIn('class="ro"', self.req("/cycle/2")[1])

    def test_an_error_keeps_what_was_typed_open(self):
        code, html = self.req("/orders/1?edit=1", {**self.order, "q_country": "", "notes": "typed"})
        self.assertEqual(code, 400)
        self.assertNotIn('class="ro"', html)
        self.assertIn("typed</textarea>", html)

    def test_cancel_order_only_while_editing(self):
        self.assertNotIn("Cancel this order", self.req("/orders/1")[1])
        self.assertIn("Cancel this order", self.req("/orders/1?edit=1")[1])

    def test_bake_record_and_count(self):
        for path in ("/cycle/1/record/b1", "/cycle/1/quality"):
            self.assertNotIn('class="ro"', self.req(path)[1])
        self.req("/cycle/1/quality", {"form": "counts", "b1_loaves_good": "2", "b1_o_loaves_good": ""})
        for path in ("/cycle/1/record/b1", "/cycle/1/quality"):
            self.assertIn('class="ro"', self.req(path)[1], path)
            self.assertNotIn('class="ro"', self.req(path + "?edit=1")[1], path)

    def test_checked_loaf(self):
        self.req("/cycle/1/quality", {"container": "1", "crust": "4", "crumb": "", "overall": "", "weight": "", "notes": "Dark base"})
        path = re.search(r'/cycle/1/quality/\d+', self.req("/cycle/1/quality")[1])[0]
        html = self.req(path)[1]
        self.assertIn('class="ro"', html)
        self.assertIn("Dark base", html)
        self.assertNotIn("Delete this whole entry", html)
        html = self.req(path + "?edit=1")[1]
        self.assertNotIn('class="ro"', html)
        self.assertIn("Delete this whole entry", html)
        self.assertIn('type="file"', html)
