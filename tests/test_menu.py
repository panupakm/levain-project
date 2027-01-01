"""Main menu: every page marks one section, old addresses work, and prices sit under More."""
import re
from bakery import screens as V
from tests import test_now  # not the class itself, or its tests would run again here

URL = test_now.URL


class Menu(test_now.Now):
    for _n in [n for n in dir(test_now.Now) if n.startswith("test_")]:
        locals()[_n] = None
    del _n

    def marked(self, path):
        code, html = self.req(path)
        self.assertEqual(code, 200, path)
        nav = re.search('<nav.*?</nav>', html, re.S)[0]
        self.assertEqual(html.count("<nav"), 1)
        return re.findall('aria-current=page><svg.*?<span>([^<]+)</span>', nav)

    def test_each_page_marks_its_section(self):
        self.req("/customers/new", {"name": "Anna"})
        for path, want in {
                "/": ["Bakes"], "/cycle/1": ["Bakes"], URL: ["Bakes"], "/cycle/1/prep/bake": ["Bakes"], "/cycle/1/orders": ["Bakes"],
                "/cycle/1/delivery": ["Bakes"], "/cycle/1/quality": ["Bakes"], "/cycle/1/schedule": ["Bakes"], "/orders": ["Orders"],
                "/orders/new": ["Orders"], "/shop": ["Orders"], "/customers": ["Orders"], "/customers/1": ["Orders"],
                "/history/country": ["History"], "/history/cheese": ["History"], "/more": ["More"], "/recipes/country": ["More", "Recipes"],
                "/recipes/starter": ["More", "Recipes"], "/durations": ["More", "Step times"], "/prices": ["More", "Prices and fees"],
                "/backup": ["More", "Backup"]}.items():
            self.assertEqual(self.marked(path), want, path)

    def test_more_lists_what_the_bar_leaves_out(self):
        html = self.req("/more")[1]
        for href, label, what, _ in V.MORE:
            self.assertIn(f'<li><a href="{href}"><span class="g">{label}<small>{what}</small>', html)

    def test_swapping_history_and_recipes_is_one_move(self):
        from unittest import mock
        bar, more = V.MENU[:2] + V.MORE[:1], V.MENU[2:] + V.MORE[1:]
        with mock.patch.object(V, "MENU", bar), mock.patch.object(V, "MORE", more):
            self.assertEqual(self.marked("/recipes/country"), ["Recipes"])
            self.assertEqual(self.marked("/history/country"), ["More", "History"])
