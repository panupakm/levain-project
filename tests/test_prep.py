"""Preparation sheet, recipes, and the upgrade of an existing book."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bakery import db, prep as P, records as R, schedule as S
from bakery.backup import Backups
from tests.test_slice_a import FOUR, Web as WebBase, at


class Sheet(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "data" / "bakery.db"
        db.init(self.path)
        self.con = db.connect(self.path)
        self.addCleanup(self.con.close)
        clock = at("2027-01-14T10:00:00")
        clock.start()
        self.addCleanup(clock.stop)
        self.c = R.cycle(self.con, R.add_cycle(self.con, "2027-01-16"))
        self.plan({1: ("country", "8"), 2: ("multigrain", "3")})

    def plan(self, slots):
        R.save_plan(self.con, self.c, "18:00", slots)

    def rows(self, day="prep", group=0):
        return {r["name"]: r for r in P.weights(self.con, self.c)[day]["groups"][group]["rows"]}

    def put(self, name, what, actual="", tick=True, day="prep"):
        P.set_weight(self.con, self.c, 1, self.rows(day)[name]["item"], what, actual, tick)

    def test_recipes_match_the_base_formula(self):
        for style, flour, water in (("country", 445.4, .725), ("cranberry", 425.1, .725),
                                    ("multigrain", 421.1, .743), ("cheese", 421.1, .743)):
            g = {r["ingredient"]: r["grams_per_loaf"] for r in P.recipe(self.con, style)}
            self.assertAlmostEqual(g["Bread flour"] + g["Whole wheat flour"], flour, 1)
            self.assertAlmostEqual(g["Water, first part"] + g["Water, held back"], flour * water, delta=.11)
            self.assertAlmostEqual(g["Salt"], flour * .02, delta=.05)
            self.assertAlmostEqual(g["Stiff starter"], flour * .11, delta=.05)

    def test_guide_is_weighed_to_the_count(self):
        self.assertEqual(self.rows()["Bread flour"]["guide"], 3136)       # 392.0 x 8
        self.assertEqual(self.rows(group=1)["Bread flour"]["guide"], 1112)  # 370.6 x 3
        self.assertEqual(self.rows("dough", 2)["Walnut and pecan, before baking"]["guide"], 90)

    def test_tick_uses_guide_and_typing_ticks(self):
        self.put("Bread flour", "done")
        r = self.rows()["Bread flour"]
        self.assertEqual((r["actual"], r["done"]), (3136, True))
        self.put("Bread flour", "done", "3,136", tick=False)
        r = self.rows()["Bread flour"]
        self.assertEqual((r["actual"], r["done"]), (None, False))
        self.put("Bread flour", "actual", "3,140.5", tick=False)
        r = self.rows()["Bread flour"]
        self.assertEqual((r["actual"], r["done"]), (3140.5, True))
        self.put("Bread flour", "done", "3140.5", tick=False)
        self.assertEqual(self.rows()["Bread flour"]["actual"], 3140.5)
        self.put("Bread flour", "actual", "")
        self.assertFalse(self.rows()["Bread flour"]["done"])

    def test_bad_weights_refused(self):
        for bad in ("abc", "nan", "-5", "0", "49,5", "99999"):
            with self.assertRaises(db.BookError, msg=bad):
                self.put("Salt", "actual", bad)
        self.con.execute("UPDATE recipe_item SET grams_per_loaf=NULL WHERE ingredient LIKE 'Flax%'")
        seeds = self.rows(group=1)["Flax seed, before soaking"]["item"]
        with self.assertRaises(db.BookError):
            P.set_weight(self.con, self.c, 2, seeds, "done", "", True)
        with self.assertRaises(db.BookError):  # ingredient of another style
            P.set_weight(self.con, self.c, 1, seeds, "actual", "5", True)

    def test_plan_change_asks_for_a_recheck(self):
        self.put("Salt", "done")
        self.plan({1: ("country", "6")})
        r = self.rows()["Salt"]
        self.assertEqual((r["moved"], r["done"], r["actual"], r["old_guide"]), (True, False, 71.2, 71.2))
        self.plan({1: ("cheese", "6")})
        self.assertEqual([x["ingredient"] for x in P.weights(self.con, self.c)["prep"]["left"]], ["Salt"])

    def test_past_sheet_keeps_its_guide_and_is_read_only(self):
        self.put("Salt", "actual", "70")
        with at("2027-01-18T09:00:00"):
            items = P.recipe(self.con, "country")
            P.save_recipe(self.con, "country", [(i["id"], i["ingredient"], "99", i["day"], i["ingredient"] == "Salt") for i in items])
            self.assertEqual({k: (r["guide"], r["actual"]) for k, r in self.rows().items()}, {"Salt": (71.2, 70)})
            with self.assertRaises(db.BookError):
                P.set_weight(self.con, self.c, 1, items[0]["id"], "done", "", True)
            with self.assertRaises(db.BookError):
                P.set_task(self.con, self.c, "oven", True)

    def test_tasks_for_each_day(self):
        t = P.tasks(self.con, self.c)
        self.assertIn("559 g", t["dough"]["before"][1]["text"])  # (392 + 139) + 5%, rounded up
        self.assertIn("at least 140 g ready", t["dough"]["before"][0]["text"])
        self.assertEqual(t["dough"]["after"][0]["when"], "18:00")
        self.assertEqual(len(t["dough"]["after"]), 16)
        self.assertNotIn("load2", [x["key"] for x in t["bake"]["before"]])
        self.plan({n: (s, "7") for n, s in FOUR.items()})
        self.assertIn("load 2: 14", P.tasks(self.con, self.c)["bake"]["before"][-1]["text"])
        P.set_task(self.con, self.c, "load2", True)
        self.assertEqual(P.progress(P.weights(self.con, self.c), P.tasks(self.con, self.c))["bake"], (1, 5))

    def test_nuts_and_sesame_are_baked_on_the_dough_day(self):
        nuts = ["Walnut and pecan, before baking", "Black and white sesame, before baking"]
        self.assertFalse(set(nuts) & set(self.rows("prep", 1)))
        self.assertEqual([self.rows("dough", 2)[n]["guide"] for n in nuts], [90, 39])
        self.assertIn("Flax seed, before soaking", self.rows("prep", 1))
        find = lambda: [x for x in P.tasks(self.con, self.c)["dough"]["before"] if x["key"].endswith("-nuts")]
        self.plan({1: ("country", "8"), 2: ("multigrain", "3"), 4: ("multigrain", "7")})
        a, b = find()
        self.assertIn("container 2, and cool them before Inclusions by ", a["text"])
        self.assertIn(": Walnut and pecan 210 g, Black and white sesame 91 g", b["text"])
        self.assertIn(f"by {self.due()['b2-step3']}: Walnut and pecan 90 g, Black and white sesame 39 g", a["text"].replace("~", ""))
        with at("2027-01-16T01:00:00"):
            self.step("b2-step2", "20:15")  # an hour late
        self.assertNotEqual(find()[0]["text"], a["text"])
        self.assertIn(self.due()["b2-step3"], find()[0]["text"])
        P.set_task(self.con, self.c, "b2-nuts", True)
        self.assertEqual([x["done"] for x in find()], [True, False])
        with at("2027-01-18T09:00:00"):
            self.assertEqual([x["text"] for x in find()], ["Bake the nuts and sesame for container 2"])
        self.plan({1: ("country", "8")})
        self.assertEqual(find(), [])

    def due(self):
        return {x["key"]: x["due"].strip("~") or x["at"] for x in P.steps(self.con, self.c)}

    def step(self, key, at=None, tick=True):
        P.set_step(self.con, self.c, key, "done" if at is None else "actual", at or "", tick)

    def test_steps_start_on_the_plan(self):
        self.plan({n: (s, "7") for n, s in FOUR.items()})
        rows, done = P._plan_and_done(self.con, self.c)
        self.assertEqual(S.project(rows, {}), {(r["batch"], r["step"]): (r["start"], r["end"]) for r in rows})
        self.assertEqual(P.step_summary(self.con, self.c)["finish"], 26 * 60 + 15)

    def test_a_late_step_moves_that_container(self):
        self.plan({1: ("country", "8")})
        before = self.due()
        self.assertEqual((before["b1-step2"], before["b1-step3"]), ("19:00", "20:40"))
        with at("2027-01-15T18:35:00"):  # planned to finish 18:15
            self.step("b1-step1")
        now = self.due()
        self.assertEqual((now["b1-step1"], now["b1-step2"], now["b1-step3"]), ("18:35", "19:20", "21:00"))
        with at("2027-01-15T19:40:00"):  # 5 minutes over, and the wait is counted from the real finish
            self.step("b1-step2")
        self.assertEqual(self.due()["b1-step3"], "21:05")
        self.step("b1-step2", tick=False)
        self.assertEqual(self.due()["b1-step2"], "19:20")

    def test_an_early_step_moves_it_forward(self):
        self.plan({1: ("country", "8")})
        with at("2027-01-15T18:10:00"):
            self.step("b1-step1")
        self.assertEqual(self.due()["b1-step2"], "18:55")

    def test_one_pair_of_hands(self):
        self.plan({n: (s, "7") for n, s in FOUR.items()})
        with at("2027-01-16T12:00:00"):
            for no, t in ((1, "18:25"), (2, "18:30"), (3, "18:45"), (4, "19:00")):
                self.step(f"b{no}-step1", t)
        d = self.due()
        self.assertEqual([d[f"b{n}-step2"] for n in FOUR], ["19:10", "19:25", "19:40", "19:55"])
        spans = sorted((x["start"], x["end"]) for x in P.steps(self.con, self.c) if x["start"])
        self.assertTrue(all(a[1] <= b[0] for a, b in zip(spans, spans[1:])))

    def test_step_times_past_midnight_and_mistakes(self):
        self.plan({1: ("country", "8")})
        with at("2027-01-16T00:50:00"):
            self.step("b1-step6", "2350")
            self.step("b1-step7", "0.15")
            self.assertEqual(self.due()["b1-step8"], "00:35")
            for key, bad in (("b1-step8", "00:55"), ("b1-step8", "00:10"), ("b1-step8", "25:00"), ("b1-step8", "x"),
                             ("b1-step5", "00:20"), ("b9-step1", "18:00")):
                with self.assertRaises(db.BookError, msg=(key, bad)):
                    self.step(key, bad)
            self.assertEqual(self.due()["b1-step1"], "")  # skipped, so not due any more
            self.step("b1-step1", "18:15")
            self.assertEqual(self.due()["b1-step8"], "00:35")
        with at("2027-01-18T09:00:00"):
            self.assertEqual(self.due()["b1-step7"], "00:15")
            with self.assertRaises(db.BookError):
                self.step("b1-step8", "00:30")

    def test_trying_it_on_another_day(self):
        self.plan({1: ("country", "8")})
        with at("2027-01-01T17:10:00"):
            self.step("b1-step1")
        self.assertEqual(self.due()["b1-step2"], "17:55")

    def test_owner_weights_per_loaf(self):
        def extras(style):
            return [r["grams_per_loaf"] for r in P.recipe(self.con, style)][3:-3]
        self.assertEqual(extras("country"), [])
        self.assertEqual(extras("cranberry"), [90])
        self.assertEqual(extras("multigrain"), [17, 25, 30, 13])
        self.assertEqual(extras("cheese"), [40, 40, 20, 3])

    def test_stiff_starter_is_2_1_1_with_5_percent_extra(self):
        g = P.weights(self.con, self.c)["dough"]["groups"][0]
        self.assertEqual([(r["name"], r["guide"]) for r in g["rows"]], [("Bread flour", 279), ("Water", 140), ("Levain", 140)])
        self.assertIn("531 g for the doughs + 5% buffer, mixed 2 : 1 : 1", g["note"])
        self.assertIn(g["note"], P.plain_text(self.c, "dough", P.weights(self.con, self.c), P.tasks(self.con, self.c)))
        # the dough itself still gets the recipe weight, without the extra
        self.assertEqual(self.rows("dough", 1)["Stiff starter"]["guide"], 392)

    def test_stiff_starter_never_falls_short(self):
        parts, extra = P.starter_recipe(self.con)
        for need in range(1, 2000):
            total = sum(P.starter_split(need, parts, extra).values())
            self.assertTrue(need * 1.05 - 1e-6 <= total < need * 1.05 + 3, need)
        self.assertEqual(list(P.starter_split(400, parts, 0).values()), [200, 100, 100])

    def test_stiff_starter_actuals_and_recipe_change(self):
        P.set_weight(self.con, self.c, 0, 1, "done", "", True)
        P.set_weight(self.con, self.c, 0, 2, "actual", "150", False)
        r = self.rows("dough")
        self.assertEqual((r["Bread flour"]["actual"], r["Water"]["actual"], r["Water"]["done"]), (279, 150, True))
        P.save_starter(self.con, "10", {1: "2", 2: "1", 3: "1"})
        r = self.rows("dough")
        self.assertEqual((r["Water"]["guide"], r["Water"]["actual"], r["Water"]["moved"]), (147, 150, True))
        for extra, flour in (("", "2"), ("-1", "2"), ("nan", "2"), ("5", ""), ("5", "0"), ("5", "x")):
            with self.assertRaises(db.BookError, msg=(extra, flour)):
                P.save_starter(self.con, extra, {1: flour, 2: "1", 3: "1"})
        with self.assertRaises(db.BookError):
            P.set_weight(self.con, self.c, 0, 9, "done", "", True)
        with at("2027-01-18T09:00:00"):
            r = self.rows("dough")
            self.assertEqual((list(r), r["Water"]["guide"], r["Water"]["actual"]), (["Bread flour", "Water"], 140, 150))

    def test_no_starter_in_the_recipe(self):
        self.con.execute("UPDATE recipe_item SET active=0 WHERE ingredient='Stiff starter'")
        self.assertIsNone(P.starter(self.con, self.c))
        self.assertEqual(P.tasks(self.con, self.c)["dough"]["before"][0]["text"], "Refresh the levain")

    def test_opens_on_the_right_day(self):
        for when, day in (("2027-01-10T09:00:00", "prep"), ("2027-01-14T23:00:00", "prep"), ("2027-01-15T09:00:00", "dough"),
                          ("2027-01-16T02:00:00", "dough"), ("2027-01-16T07:00:00", "bake"), ("2027-02-01T07:00:00", "bake")):
            with at(when):
                self.assertEqual(P.today_tab(self.c), day, when)


class Upgrade(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "data" / "bakery.db"
        with patch("bakery.db.migrate"):  # the book exactly as 2.0.0-sliceA.1 made it
            db.init(self.path)
        con = db.connect(self.path)
        R.add_cycle(con, "2027-01-16")
        con.commit()
        con.close()

    def version(self, path):
        con = sqlite3.connect(path)
        try:
            return con.execute("PRAGMA user_version").fetchone()[0]
        finally:
            con.close()

    def test_old_book_is_copied_then_upgraded_once(self):
        db.init(self.path)
        db.init(self.path)
        copies = list((self.path.parent / "backups").glob("before-upgrade-*.db"))
        self.assertEqual(len(copies), 1)
        self.assertEqual((self.version(copies[0]), self.version(self.path)), (0, db.VERSION))
        self.assertEqual(db.counts(self.path)["cycles"], 1)

    def test_failed_upgrade_changes_nothing(self):
        with patch("bakery.db.seed_recipes", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                db.init(self.path)
        self.assertEqual(self.version(self.path), 0)
        self.assertIsNone(db.counts(self.path)["ingredient weights"])
        db.init(self.path)
        self.assertEqual(self.version(self.path), db.VERSION)

    def test_version_2_book_keeps_edits_and_weights(self):
        with patch("bakery.db.VERSION", 2), patch("bakery.db.SCHEMA_3", "SELECT 1"), patch("bakery.db.apply_owner_weights"):
            db.migrate(self.path)
        con = db.connect(self.path)
        self.addCleanup(con.close)
        ids = {r["ingredient"]: r["id"] for r in con.execute("SELECT * FROM recipe_item WHERE style='multigrain'")}
        con.execute("UPDATE recipe_item SET grams_per_loaf=380 WHERE id=?", (ids["Bread flour"],))
        con.execute("INSERT INTO recipe_item (style, sort, ingredient, day, grams_per_loaf) VALUES ('multigrain',9,'Flax','prep',20)")
        con.execute("INSERT INTO recipe_item (style, sort, ingredient, day, grams_per_loaf) VALUES ('multigrain',10,'Honey','dough',8)")
        con.execute("INSERT INTO batch VALUES (1,1,'multigrain',8)")
        for name, g in (("Nuts (walnut, pecan)", 200), ("Seeds", 300)):
            con.execute("INSERT INTO prep_weight VALUES (1,1,?,'multigrain',8,?,'prep',?,?,1,'x')", (ids[name], name, g, g))
        con.commit()
        db.init(self.path)
        got = [(r["ingredient"].split(",")[0], r["grams_per_loaf"]) for r in P.recipe(con, "multigrain")]
        self.assertEqual(got[0], ("Bread flour", 380))
        self.assertEqual(got[3:7], [("Flax seed", 17), ("Sprouted sunflower", 25), ("Walnut and pecan", 30), ("Black and white sesame", 13)])
        self.assertEqual(got[-1], ("Honey", 8))
        self.assertEqual(len(got), 11)
        with at("2027-01-14T10:00:00"):
            w = P.weights(con, R.cycle(con, 1))
            nuts = next(r for r in w["dough"]["groups"][1]["rows"] if r["name"].startswith("Walnut"))
            self.assertEqual((nuts["actual"], nuts["guide"], nuts["moved"]), (200, 240, True))
            self.assertEqual([r["ingredient"] for r in w["prep"]["left"]], ["Seeds"])

    def test_flax_correction_keeps_an_owner_edit(self):
        for before, after in ((27, 17), (20, 20)):
            db.init(self.path)
            con = db.connect(self.path)
            con.execute("UPDATE recipe_item SET grams_per_loaf=? WHERE ingredient LIKE 'Flax%'", (before,))
            con.execute("PRAGMA user_version = 3")
            con.commit()
            con.close()
            db.init(self.path)
            con = db.connect(self.path)
            self.assertEqual({r["ingredient"]: r["grams_per_loaf"] for r in P.recipe(con, "multigrain")}["Flax seed, before soaking"], after)
            con.close()

    def test_version_4_book_moves_the_nuts_once(self):
        db.init(self.path)
        con = db.connect(self.path)
        self.addCleanup(con.close)
        con.execute("UPDATE recipe_item SET day='prep' WHERE day='dough' AND (ingredient LIKE 'Walnut%' OR ingredient LIKE '%sesame%')")
        con.execute("UPDATE recipe_item SET grams_per_loaf=27 WHERE ingredient LIKE 'Flax%'")  # the owner's own later choice
        con.execute("PRAGMA user_version = 4")
        con.commit()
        db.init(self.path)
        got = {r["ingredient"].split(",")[0]: (r["day"], r["grams_per_loaf"]) for r in P.recipe(con, "multigrain")}
        self.assertEqual((got["Walnut and pecan"], got["Black and white sesame"]), (("dough", 30), ("dough", 13)))
        self.assertEqual((got["Flax seed"], got["Sprouted sunflower"]), (("prep", 27), ("prep", 25)))

    def test_restoring_an_old_copy_upgrades_it(self):
        b = Backups(self.path)
        b.write("2027-01-16")
        db.init(self.path)
        b.restore("bakery-2027-01-16.db")
        self.assertEqual(self.version(self.path), db.VERSION)
        self.assertEqual(db.counts(self.path)["cycles"], 1)

    def test_newer_book_is_refused(self):
        con = sqlite3.connect(self.path)
        con.execute(f"PRAGMA user_version = {db.VERSION + 1}")
        con.close()
        with self.assertRaises(db.BookError):
            db.init(self.path)


class Screens(WebBase):
    def test_plan_leads_to_sheet_and_saves(self):
        self.req("/", {"bake_date": "2099-01-03"})
        self.assertNotIn("Preparation sheet", self.req("/cycle/1")[1])
        self.assertIn("Nothing is planned", self.req("/cycle/1/prep")[1])
        _, html = self.req("/cycle/1", {"mix_start": "18:00", "s1": "country", "n1": "8"})
        self.assertIn("Container 1: Country loaf, 8 loaves", html)
        self.assertIn("3,136 g", html)
        code, html = self.req("/cycle/1/prep/prep", {"what": "actual", "batch": "1", "item": "1", "actual": "3150", "done": "0"})
        self.assertEqual(code, 200)
        self.assertIn("+14 g from guide", html)
        self.assertIn("1/3 done", html)
        self.assertEqual(self.req("/cycle/1/prep/prep", {"what": "actual", "batch": "1", "item": "1", "actual": "x"})[0], 400)
        self.assertEqual(self.req("/cycle/1/prep/monday")[0], 404)
        self.assertIn("1/16 done", self.req("/cycle/1/prep/dough", {"task": "levain_refresh", "done": "1"})[1])

    def test_step_screen(self):
        self.req("/", {"bake_date": "2099-01-03"})
        self.req("/cycle/1", {"mix_start": "18:00", "s1": "country", "n1": "8", "s3": "cheese", "n3": "3"})
        url = "/cycle/1/prep/dough"
        code, html = self.req(url, {"what": "actual", "task": "b1-step1", "actual": "18:35", "done": "0"})
        self.assertEqual(code, 200)
        self.assertIn("Plan 18:15, +20 min", html)
        self.assertIn('data-tick="t-b1-step2"', html)
        self.assertIn('data-tick="t-b3-step1"', html)
        code, html = self.req(url, {"what": "actual", "task": "b1-step1", "actual": "<b>", "done": "0"})
        self.assertEqual(code, 400)
        self.assertIn("19:05 or 1905", html)

    def test_stiff_starter_recipe_page(self):
        self.assertIn("263 g bread flour, 132 g water, 132 g levain", self.req("/recipes/starter")[1])
        good = {"p_1": "2", "p_2": "1", "p_3": "1", "extra": "0"}
        code, html = self.req("/recipes/starter", good)
        self.assertEqual(code, 200)
        self.assertIn("250 g bread flour, 125 g water, 125 g levain", html)
        self.assertEqual(self.req("/recipes/starter", {**good, "p_1": "<b>"})[0], 400)
        self.assertIn('href="/recipes/starter"', self.req("/recipes/country")[1])

    def test_recipe_edit_add_remove(self):
        page = {"i_7": "Bread flour", "g_7": "380", "d_7": "prep", "i_8": "Whole wheat flour", "g_8": "51", "d_8": "prep", "x_8": "on",
                "i_new0": "งาดำ <b>", "g_new0": "12.5", "d_new0": "bake", "i_new1": "", "g_new1": "", "d_new1": "prep"}
        code, html = self.req("/recipes/cranberry", page)
        self.assertEqual(code, 200)
        self.assertIn("งาดำ &lt;b&gt;", html)
        self.assertNotIn("Whole wheat flour", html)
        code, html = self.req("/recipes/cranberry", {**page, "g_7": "lots", "i_new0": ""})
        self.assertEqual(code, 400)
        self.assertEqual(self.req("/recipes/rye")[0], 404)


del WebBase  # otherwise its own tests would run twice

if __name__ == "__main__":
    unittest.main()
