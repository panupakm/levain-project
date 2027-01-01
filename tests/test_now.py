"""Now tab: one job at a time, Done, Undo, and times around midnight."""
import re
from bakery import db, prep as P, records as R
from tests.test_slice_a import Web as WebBase, at

URL = "/cycle/1/prep/dough"


class Now(WebBase):
    test_whole_flow = test_ac9_3_restore_needs_confirmation = test_other_sites_cannot_write_or_read = None

    def setUp(self):
        super().setUp()
        self.clock("2027-01-14T10:00:00")
        self.req("/", {"bake_date": "2027-01-16"})
        self.req("/cycle/1", {"mix_start": "18:00", "s1": "country", "n1": "8", "s2": "multigrain", "n2": "7", "s3": "cheese", "n3": "3"})
        self.clock("2027-01-15T18:20:00")

    def clock(self, text):
        p = at(text)
        p.start()
        self.addCleanup(p.stop)

    def tasks(self):
        con = db.connect(self.app.book)
        try:
            return P.saved_tasks(con, R.cycle(con, 1)), [(x["key"], x["start"], x["end"], x["at"]) for x in P.steps(con, R.cycle(con, 1))]
        finally:
            con.close()

    def press(self, key, what="done", actual=""):
        return self.req(URL, {"now": "1", "task": key, "what": what, "actual": actual})

    def job(self, html=None):
        found = re.search('id="job"[^>]* data-key="([^"]+)"', html or self.req(URL)[1])
        return found and found[1]

    def test_one_job_and_one_done_button(self):
        html = self.req(URL)[1]
        self.assertEqual(self.job(html), "b1-step1")
        self.assertEqual(html.count("data-finish=\"1\""), 1)
        self.assertIn("5 min late", html)
        self.assertIn('<small id="off" hidden>', html)  # never "On plan" while this job is late
        self.assertEqual(len(re.findall('<li><span class="t">', html)), 3)
        self.assertIn("Bake the nuts and sesame for container 2", html)
        self.assertNotIn("data-item=", html)

    def test_done_saves_now_and_undo_restores_everything(self):
        self.press("b1-step1", "actual", "18:12")
        before = self.tasks()
        self.press("b2-step1")
        saved, after = self.tasks()
        self.assertEqual(saved["b2-step1"], "2027-01-15T18:20:00+07:00")
        self.assertNotEqual(after, before[1])
        self.assertEqual(self.press("b2-step1", "undo", saved["b2-step1"])[0], 200)
        self.assertEqual(self.tasks(), before)
        self.assertEqual(before[0]["b1-step1"][11:16], "18:12")

    def test_undo_is_refused_after_a_later_step(self):
        self.clock("2027-01-15T20:06:00")
        self.press("b1-step1", "done")
        stamp = self.tasks()[0]["b1-step1"]
        self.press("b1-step2", "done")
        code, html = self.press("b1-step1", "undo", stamp)
        self.assertEqual(code, 400)
        self.assertIn("later step", html)

    def test_undo_never_removes_someone_elses_time(self):
        self.press("b1-step1")
        stamp = self.tasks()[0]["b1-step1"]
        self.req(URL + "/steps", {"task": "b1-step1", "what": "actual", "actual": "18:10"})
        code, html = self.press("b1-step1", "undo", stamp)
        self.assertEqual(code, 400)
        self.assertIn("nothing was undone", html)
        self.assertEqual(self.press("b1-step1", "undo", "")[0], 400)
        self.assertEqual(self.tasks()[0]["b1-step1"][11:16], "18:10")

    def test_second_phone_keeps_the_first_time(self):
        self.press("b1-step1", "actual", "18:12")
        self.assertEqual(self.press("b1-step1")[0], 200)
        code, html = self.press("b1-step1", "actual", "18:19")
        self.assertEqual(code, 400)
        self.assertIn("already finished at 18:12", html)
        self.assertEqual(self.tasks()[0]["b1-step1"][11:16], "18:12")

    def test_failed_save_keeps_the_job(self):
        for bad in ("19:05", "1905", "", "banana", "2561"):
            code, html = self.press("b1-step1", "actual", bad)
            self.assertEqual((code, self.job(html)), (400, "b1-step1"), bad)
        self.assertEqual(self.tasks()[0], {})

    def test_late_finish_moves_later_steps(self):
        self.clock("2027-01-15T18:55:00")
        self.press("b1-step1")
        rows = {k: (a, b) for k, a, b, _ in self.tasks()[1]}
        self.assertEqual(rows["b1-step2"][0], 19 * 60 + 40)  # planned 19:00, finished 40 min late
        self.assertIn("behind plan", self.req(URL)[1])

    def test_after_midnight(self):
        for n in range(1, 8):
            self.press(f"b1-step{n}", "actual", "1815")
        self.clock("2027-01-16T00:20:00")
        self.press("b1-step8", "actual", "2355")
        self.assertEqual(self.tasks()[0]["b1-step8"][:16], "2027-01-15T23:55")
        self.press("b2-step1", "actual", "00:10")
        self.assertEqual(self.tasks()[0]["b2-step1"][:16], "2027-01-16T00:10")
        self.assertEqual(self.press("b2-step2", "actual", "0:40")[0], 400)
        self.press("b2-step2")
        self.assertEqual(self.tasks()[0]["b2-step2"][:16], "2027-01-16T00:20")

    def test_done_is_the_real_time_however_late(self):
        self.clock("2027-01-16T08:00:00")
        self.press("b1-step1")
        self.assertEqual(self.tasks()[0]["b1-step1"][:16], "2027-01-16T08:00")

    def test_all_finished(self):
        self.clock("2027-01-16T02:40:00")
        for no in (1, 2, 3):
            for n in range(1, 9):
                self.press(f"b{no}-step{n}")
        html = self.req(URL)[1]
        self.assertIsNone(self.job(html))
        self.assertIn("All dough is in the fridge", html)
        self.assertIn("after 02:30", html)

    def test_each_tab_has_its_own_address(self):
        self.assertIn("data-item=", self.req(URL + "/weigh")[1])
        self.assertNotIn("data-step=", self.req(URL + "/weigh")[1])
        steps = self.req(URL + "/steps")[1]
        self.assertIn("data-step=", steps)
        self.assertIn('data-field="dough_temp_c"', steps)
        everything = self.req(URL + "/print")[1]
        self.assertTrue("data-item=" in everything and "data-step=" in everything)
        self.assertEqual(self.req(URL + "/other")[0], 404)
        self.assertEqual(self.req("/cycle/1/prep/bake/weigh")[0], 404)

    def test_past_night_is_read_only(self):
        self.press("b1-step1")
        self.clock("2027-01-20T10:00:00")
        html = self.req(URL)[1]
        self.assertNotIn("data-finish", html)
        self.assertIn("18:20", html)
        self.assertEqual(self.press("b2-step1")[0], 400)

    def test_late_job_shows_the_finish_as_if_done_now(self):
        self.clock("2027-01-15T19:55:00")
        before = self.tasks()
        html = self.req(URL)[1]
        shown = re.search(r'class="finish".*?<strong>([^<]+)</strong>', html, re.S)[1]
        self.assertIn('<small id="ifnow">If you finish this step now</small>', html)
        self.assertEqual(self.tasks(), before)  # display only
        self.press("b1-step1")
        after = re.search(r'data-plan="(\d+)"', self.req(URL)[1])[1]
        self.assertEqual(shown, f"{int(after) // 60 % 24:02}:{int(after) % 60:02}")

    def test_on_time_job_shows_the_plan(self):
        self.clock("2027-01-15T18:05:00")
        html = self.req(URL)[1]
        self.assertIn('<small id="ifnow" hidden>', html)
        self.assertIn('<small id="off">On plan</small>', html)

    def test_fonts_are_served_by_the_app(self):
        import urllib.request
        with urllib.request.urlopen(f"http://127.0.0.1:{self.srv.server_port}/fonts/b700.woff2") as f:
            self.assertEqual((f.headers["Content-Type"], f.read(4)), ("font/woff2", b"wOF2"))
