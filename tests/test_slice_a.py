"""Each test name starts with the acceptance criterion it covers."""
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from bakery import db, records as R, schedule as S
from bakery.backup import Backups
from bakery.web import App, make_server

FOUR = {1: "country", 2: "cranberry", 3: "multigrain", 4: "cheese"}


def at(text):
    return patch("bakery.db.now", lambda: datetime.fromisoformat(text + "+07:00"))


class Schedule(unittest.TestCase):
    def times(self, rows, step):
        return [f"{S.clock(r['start'])}-{S.clock(r['end'])}" for r in rows if r["step"] == step]

    def test_ac2_1_stated_clock_times(self):
        rows = S.build(FOUR, S.DEFAULTS)
        self.assertEqual(self.times(rows, 1), ["18:00-18:15", "18:15-18:30", "18:30-18:45", "18:45-19:00"])
        self.assertEqual(self.times(rows, 3), ["20:40-20:50", "20:50-21:00", "21:00-21:10", "21:10-21:20"])
        self.assertEqual(self.times(rows, 7)[3], "01:25-01:40")
        self.assertEqual(self.times(rows, 8)[3], "02:00-02:15")
        self.assertEqual(S.clock(S.finish(rows)), "02:15")

    def test_ac2_1_one_pair_of_hands(self):
        rows = S.build(FOUR, S.DEFAULTS)
        self.assertEqual(len(rows), 32)
        for a, b in zip(rows, rows[1:]):
            self.assertLessEqual(a["end"], b["start"])

    def test_ac2_2_every_duration_moves_the_finish(self):
        for stage in S.DEFAULTS:
            d = {**S.DEFAULTS, stage: S.DEFAULTS[stage] + 20}
            self.assertGreater(S.finish(S.build(FOUR, d)), S.LATEST, stage)

    def test_ac2_2_warns_only_after_0230(self):
        text = lambda extra: S.plain_text(S.build(FOUR, {**S.DEFAULTS, "wait_mix2": extra}), "2027-01-16", db.STYLE_NAME)
        self.assertNotIn("WARNING", text(15))
        self.assertIn("WARNING", text(16))

    def test_ac2_3_country_coils_at_4_and_5_only(self):
        for r in S.build(FOUR, S.DEFAULTS):
            if r["step"] in (4, 5):
                self.assertEqual(r["action"], "Coil fold" if r["style"] == "country" else "Stretch-and-fold")
            else:
                self.assertNotIn("old", r["action"])

    def test_fewer_batches_keep_dough_times(self):
        full = [r for r in S.build(FOUR, S.DEFAULTS) if r["batch"] == 2]
        self.assertEqual(S.build({2: "cranberry"}, S.DEFAULTS), full)


class Book(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "data" / "bakery.db"
        db.init(self.path)
        self.con = db.connect(self.path)
        self.addCleanup(self.con.close)

    def cyc(self, day):
        c = R.cycle(self.con, R.add_cycle(self.con, day))
        R.save_plan(self.con, c, "18:00", {n: (s, "7") for n, s in FOUR.items()})
        return c

    def load(self, c, key="b1"):
        return R.load(self.con, c, key)

    def test_ac1_3_partial_then_complete(self):
        with at("2027-01-16T10:00:00"):
            c = self.cyc("2027-01-16")
            self.assertEqual(self.load(c)["status"], "not started")
            R.save(self.con, c, "b1", {"crust_score": "4"})
            self.assertEqual(self.load(c)["status"], "partial")
            full = {f: {"time": "19:00", "text": "", "score": "3"}.get(R.FIELDS[f][1], "5")
                    for f in R.fields_for("country") if f not in R.NOT_NEEDED}
            R.save(self.con, c, "b1", full)
            self.assertEqual(self.load(c)["status"], "complete")

    def test_ac1_4_past_is_append_only(self):
        with at("2027-01-17T23:00:00"):
            c = self.cyc("2027-01-16")
            R.save(self.con, c, "b1", {"dough_temp_c": "25.5", "sold": "7"})
            R.save(self.con, c, "b1", {"dough_temp_c": "26", "o_dough_temp_c": "25.5"})
            self.assertEqual(self.load(c)["notes"], [])
        with at("2027-01-18T00:00:00"):
            with self.assertRaises(db.BookError):
                R.save(self.con, c, "b1", {"dough_temp_c": "20", "o_dough_temp_c": "26"})
            with self.assertRaises(db.BookError):
                R.correct(self.con, c, "b1", "dough_temp_c", "24", " ")
            R.correct(self.con, c, "b1", "dough_temp_c", "24.5", "misread")
            R.correct(self.con, c, "b1", "sold", "8", "one more found")
            R.save(self.con, c, "b1", {"room_temp_c": "28"})
            s = self.load(c)
            self.assertEqual((s["original"]["dough_temp_c"], s["current"]["dough_temp_c"]), (26.0, 24.5))
            self.assertEqual((s["original"]["sold"], s["current"]["sold"]), (7, 8))
            self.assertEqual(len(s["notes"]), 3)
            self.assertTrue(s["notes"][0]["noted_at"].endswith("+07:00"))
        for sql in ("UPDATE bake_note SET note='x'", "DELETE FROM bake_note", "DELETE FROM bake_record"):
            with self.assertRaises(sqlite3.IntegrityError):
                self.con.execute(sql)

    def test_ac1_5_unaccounted(self):
        with at("2027-01-16T10:00:00"):
            c = self.cyc("2027-01-16")
            R.save(self.con, c, "b4", {"loaves_good": "8", "sold": "6"})
            self.assertIsNone(self.load(c, "b4")["unaccounted"])
            R.save(self.con, c, "b4", {"kept_home": "1"})
            self.assertEqual(self.load(c, "b4")["unaccounted"], 1)

    def test_ac1_2_three_bakes_with_deltas(self):
        with at("2027-02-27T10:00:00"):
            for day, mix, temp, score in [("2027-01-02", "18:00", "20", "1"), ("2027-01-16", "18:00", "24", "3"),
                                          ("2027-01-30", "23:50", "25.5", "5"), ("2027-02-13", "00:10", "25", "4")]:
                R.save(self.con, self.cyc(day), "b1", {"mix1_at": mix, "dough_temp_c": temp, "crust_score": score})
        h = R.history(self.con, "country")
        self.assertEqual([b["cycle"]["bake_date"] for b in h], ["2027-02-13", "2027-01-30", "2027-01-16"])
        self.assertEqual([h[0]["delta"][f] for f in ("mix1_at", "dough_temp_c", "crust_score")], ["+20 min", "-0.5 °C", "-1 pt"])
        self.assertEqual(h[1]["delta"]["mix1_at"], "+350 min")
        self.assertEqual(h[2]["delta"], {})

    def test_rule_1_limits(self):
        with at("2027-01-10T10:00:00"):
            c = self.cyc("2027-01-16")
            R.save(self.con, c, "b1", {"sold": "28"})
            with self.assertRaises(db.BookError):
                R.save(self.con, c, "b4", {"sold": "5"})
            self.con.rollback()
            c = self.cyc("2027-01-16")
            R.save_plan(self.con, c, "18:00", {n: (s, "7") for n, s in FOUR.items()})
            R.save_plan(self.con, c, "18:00", {n: (s, "8") for n, s in FOUR.items()})  # 32, the owner's maximum since 2.7.0
            for bad in ({1: ("country", "9")}, {1: ("country", "")}):
                with self.assertRaises(db.BookError):
                    R.save_plan(self.con, c, "18:00", bad)
            with self.assertRaises(db.BookError):
                R.add_cycle(self.con, "2027-01-15")

    def test_bad_numbers_refused(self):
        c = self.cyc("2099-01-03")
        for f, v in (("dough_temp_c", "nan"), ("oven_top_c", "2.5"), ("crust_score", "6"), ("mix1_at", "25:00")):
            with self.assertRaises(db.BookError):
                R.save(self.con, c, "b1", {f: v})

    def test_stale_screen_does_not_blank_newer_values(self):
        c = self.cyc("2099-01-03")
        R.save(self.con, c, "b1", {"room_temp_c": "28", "o_room_temp_c": ""})
        R.save(self.con, c, "b1", {"room_temp_c": "", "o_room_temp_c": "", "sold": "3", "o_sold": ""})
        self.assertEqual(self.load(c)["current"]["room_temp_c"], 28.0)


class Backup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "data" / "bakery.db"
        db.init(self.path)
        self.b = Backups(self.path)

    def add(self, day):
        con = db.connect(self.path)
        R.add_cycle(con, day)
        con.commit()
        con.close()

    def test_ac9_1_daily_copy_keeps_14(self):
        for n in range(1, 19):
            with at(f"2027-01-{n:02d}T20:00:00"):
                self.b.used()
        self.assertEqual(len(self.b.daily()), 14)
        self.assertEqual(self.b.daily()[0].name, "bakery-2027-01-17.db")
        with at("2027-01-19T00:00:00"):
            self.b.rollover()
        self.assertEqual(self.b.daily()[0].name, "bakery-2027-01-18.db")

    def test_ac9_1_unused_days_make_no_copy(self):
        with at("2027-01-01T20:00:00"):
            self.b.used()
            self.b.close()
        with at("2027-01-05T09:00:00"):
            self.b.rollover()
        self.assertEqual([p.name for p in self.b.daily()], ["bakery-2027-01-01.db"])

    def test_ac9_3_restore_replaces_and_keeps_the_old_book(self):
        self.add("2027-01-16")
        with at("2027-01-16T20:00:00"):
            self.b.write("2027-01-16")
            self.add("2027-01-30")
            self.b.restore("bakery-2027-01-16.db")
        self.assertEqual(db.counts(self.path)["cycles"], 1)
        self.assertEqual(db.counts(next(self.b.dir.glob("before-restore-*")))["cycles"], 2)

    def test_damaged_copy_is_refused(self):
        self.add("2027-01-16")
        (self.b.dir / "bakery-2027-01-01.db").write_bytes(b"not a database, just some bytes" * 50)
        with self.assertRaises(db.BookError):
            self.b.restore("bakery-2027-01-01.db")
        self.assertEqual(db.counts(self.path)["cycles"], 1)

    def test_rc5_book_is_refused_untouched(self):
        other = self.path.parent / "rc5.db"
        con = sqlite3.connect(other)
        con.execute('CREATE TABLE "order" (id INTEGER)')
        con.commit()
        con.close()
        before = other.read_bytes()
        with self.assertRaises(db.BookError):
            db.init(other)
        self.assertEqual(other.read_bytes(), before)


class Web(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "data" / "bakery.db"
        db.init(path)
        self.app = App(path, Backups(path))
        self.srv = make_server(self.app, "127.0.0.1", 0)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.base = f"http://127.0.0.1:{self.srv.server_port}"
        a = self.app.access
        a.name = "127.0.0.1"  # as on a computer without IPv6; test_lock uses the usual name
        self.cookie = a.sign_in(a.new_link(0).split("/in/")[1])

    def signed(self, headers=()):
        """Headers as the signed-in browser on the computer sends them. None leaves one out."""
        both = {"Cookie": f"{self.app.access.cookie}={self.cookie}", "Origin": self.base, **dict(headers)}
        return {k: v for k, v in both.items() if v is not None}

    PHONE = "https://mac.example.ts.net:8443"  # made up, like the PIN

    def phone_server(self):
        """The port that only Tailscale Serve would point to."""
        if not hasattr(self, "private"):
            self.app.access.address = self.PHONE
            self.private = make_server(self.app, "127.0.0.1", 0, True)
            threading.Thread(target=self.private.serve_forever, daemon=True).start()
            self.addCleanup(self.private.server_close)
            self.addCleanup(self.private.shutdown)
        return self.private.server_port

    def on_phone(self, path, form=None, **headers):
        """As a phone unlocked with the PIN asks it, through Tailscale Serve."""
        port = self.phone_server()
        if not self.app.access.phones:
            self.app.access.set_pin("482915", "482915")
            self.pass_ = self.app.access.try_pin("482915")[0]
        return self.req(f"http://127.0.0.1:{port}{path}", form, **{"Host": self.PHONE[8:], "Origin": self.PHONE, "Cookie": f"{self.app.access.phone_cookie}={self.pass_}", **headers})

    def req(self, path, form=None, **headers):
        data = urllib.parse.urlencode(form).encode() if form is not None else None
        r = urllib.request.Request(path if path.startswith("http") else self.base + path, data, self.signed(headers))
        try:
            with urllib.request.urlopen(r) as f:
                return f.status, f.read().decode()
        except urllib.error.HTTPError as x:
            return x.code, x.read().decode()

    def test_whole_flow(self):
        self.assertEqual(self.req("/", {"bake_date": "2099-01-03"})[0], 200)
        plan = {"mix_start": "18:00", **{f"s{n}": s for n, s in FOUR.items()}, **{f"n{n}": "6" for n in FOUR}}
        self.assertEqual(self.req("/cycle/1", plan)[0], 200)
        _, html = self.req("/cycle/1/schedule")
        self.assertIn("02:00–02:15", html)
        self.assertIn("Copy as text", html)
        thai = "คุณหญิงสมศรี ณ อยุธยา: ขนมปังนุ่มมาก <b>"
        _, html = self.req("/cycle/1/record/b1", {"feedback": thai, "loaves_good": "6", "sold": "4", "kept_home": "1"})
        self.assertIn("คุณหญิงสมศรี ณ อยุธยา: ขนมปังนุ่มมาก &lt;b&gt;", html)
        self.assertIn("Partial record", html)
        self.assertIn("1 unaccounted", html)
        self.assertEqual(self.req("/history/country")[0], 200)
        code, html = self.req("/cycle/1/record/b1", {"oven_top_c": "999", "issues": "kept text"})
        self.assertEqual(code, 400)
        self.assertIn("kept text", html)
        self.assertEqual(self.req("/cycle/1/record/b2x")[0], 404)
        self.assertEqual(self.req("/cycle/7")[0], 404)

    def test_ac9_3_restore_needs_confirmation(self):
        self.req("/backup", {})
        name = self.app.backups.daily()[0].name
        self.req("/", {"bake_date": "2099-01-03"})
        _, html = self.req(f"/backup/restore/{name}")
        self.assertIn("not merged", html)
        self.assertEqual(self.req(f"/backup/restore/{name}", {})[0], 400)
        self.assertEqual(db.counts(self.app.book)["cycles"], 1)
        code, html = self.req(f"/backup/restore/{name}", {"sure": "yes"})
        self.assertIn("Book replaced", html)
        self.assertEqual(db.counts(self.app.book)["cycles"], 0)

    def test_other_sites_cannot_write_or_read(self):
        self.assertEqual(self.req("/", {"bake_date": "2099-01-03"}, Origin="http://evil.example")[0], 403)
        self.assertEqual(self.req("/", Host="evil.example")[0], 403)


if __name__ == "__main__":
    unittest.main()
