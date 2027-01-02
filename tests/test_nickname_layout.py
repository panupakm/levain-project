"""Nickname screens and search in a real browser. Skipped without Playwright and Chromium, like test_layout."""
import os
import unittest

from tests import test_facebook_layout, test_layout, test_messenger

SHOTS = os.environ.get("FB_SHOTS")
LONG = "ชื่อเล่นที่ยาวมากสำหรับทดสอบการตัดบรรทัด"


@unittest.skipUnless(test_layout.sync_playwright and test_layout.CHROME, "needs Playwright and Chromium")
class NicknameLayout(test_messenger.Messenger):
    for _n in [n for n in dir(test_messenger.Messenger) if n.startswith("test_")]:
        locals()[_n] = None
    del _n

    go, fits, press = (getattr(test_facebook_layout.FacebookLayout, n) for n in ("go", "fits", "press"))

    def setUp(self):
        super().setUp()
        test_layout.Layout.browser(self)
        self.page = self.chrome.new_page(viewport={"width": 390, "height": 844})
        self.page.set_default_timeout(8000)
        self.errors = []
        self.page.on("pageerror", lambda x: self.errors.append(str(x)))
        self.addCleanup(lambda: self.assertEqual(self.errors, []))

    def people(self):
        for form in ({"name": "มะลิ ตัวอย่าง", "nickname": "พลอย", "phone": "0800000000", "line": "mali_example"},
                     {"name": "กานดา ตัวอย่าง", "nickname": "พลอย", "line": "kanda_example"},
                     {"name": "Nok Example", "nickname": "Ploy", "facebook": "Nok Example"},
                     {"name": "Somchai Example", "phone": "0800000001"}, {"name": "Anna Example", "nickname": LONG}):
            self.post("/customers/new", **form)

    def found(self, words):
        self.page.fill("#find", words)
        return self.page.evaluate("[...document.querySelectorAll('.people li')].filter(x => x.offsetParent).map(x => x.firstChild.firstChild.textContent)")

    def test_search_in_all_lists(self):
        self.people()
        self.connect()
        both = ["กานดา ตัวอย่าง", "มะลิ ตัวอย่าง"]
        for name, path in (("customers", "/customers"), ("add-order", "/orders/new"), ("chat", self.url() + "#order"), ("combine", "/customers/4/merge")):
            self.go(path)
            with self.subTest(path=name):
                for words, want in (("พลอย", both), ("พล", both), ("ploy", ["Nok Example"]), ("PLOY", ["Nok Example"]), ("lo", ["Nok Example"]),
                                    ("พลอย มะลิ", ["มะลิ ตัวอย่าง"]), ("0800000000", ["มะลิ ตัวอย่าง"]), ("zzz", [])):
                    self.assertEqual(self.found(words), want, words)
                self.assertTrue(self.page.locator("#none").is_visible())
                self.found("พลอย")
                self.fits("nick-" + name)

    def test_screens_fit_and_edit(self):
        p = self.page
        self.people()
        for cid, kind in ((1, "flash"), (3, "pickup"), (5, "lalamove")):
            self.post(f"/customers/{cid}/order", channel="line", delivery_date="2027-01-17", delivery_type=kind, address="99/9 ถนนตัวอย่าง", q_country="1", token=f"t{cid}")
        self.post("/customers/5/order", channel="line")
        for name, path in (("new-order", "/customers/1/order"), ("orders", "/cycle/1/orders"), ("packing", "/cycle/1/delivery"), ("combine-check", "/customers/1/merge/3"),
                           ("long", "/customers/5"), ("customer", "/customers/1")):
            self.go(path)
            self.fits("nick-" + name)
        p.get_by_role("link", name="Edit", exact=True).first.click()
        p.get_by_label("Nickname", exact=True).fill("มะ")
        self.fits("nick-edit")
        self.press("Save details")
        p.get_by_text("Nickname มะ", exact=True).wait_for()
        self.go("/customers/1/merge/3")
        self.press("Combine into มะลิ ตัวอย่าง")
        p.get_by_text("Also called Ploy").first.wait_for()
        self.fits("nick-combined")
        self.go("/customers/new")
        p.get_by_label("Name", exact=True).fill("มะลิ ตัวอย่าง")
        p.get_by_label("Nickname", exact=True).fill("แป้ง")
        self.press("Add customer")
        p.get_by_role("button", name="Same person").wait_for()
        self.fits("nick-same-person")
        self.press("Same person")
        p.get_by_text("Also called แป้ง").first.wait_for()

    def test_print(self):
        """The printed orders list and packing sheet, as an A4 PDF."""
        self.people()
        self.post("/customers/1/order", channel="line", delivery_date="2027-01-17", delivery_type="flash", address="99/9 x", q_country="1", token="t1")
        for name, path, shows in (("orders", "/cycle/1/orders", True), ("packing", "/cycle/1/delivery", True), ("labels", "/cycle/1/labels", False), ("addresses", "/cycle/1/addresses", False)):
            self.go(path)
            self.page.emulate_media(media="print")
            self.assertEqual("พลอย" in self.page.inner_text("body"), shows, name)
            if SHOTS:
                self.page.pdf(path=f"{SHOTS}/nick-print-{name}.pdf", format="A4")


if __name__ == "__main__":
    unittest.main()
