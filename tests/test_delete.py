"""Deleting a bake: everything of that bake goes, nothing else does, and a copy is kept."""
import sqlite3
from bakery import db, records as R
from tests.test_slice_a import Web as WebBase

CHILDREN = ("batch", "bake_record", "quality_check", "order", "plan_from_orders", "prep_weight", "starter_weight", "prep_task")


class Delete(WebBase):
    for _n in [n for n in dir(WebBase) if n.startswith("test_")]:
        locals()[_n] = None
    del _n

    def setUp(self):
        super().setUp()
        self.book = self.app.book

    def rows(self, sql, *a):
        con = db.connect(self.book)
        try:
            return [tuple(r) for r in con.execute(sql, a)]
        finally:
            con.close()

    def fill(self):
        self.req("/orders/new", {"name": "Ann", "phone": "0811111111"})
        for day, token in (("2099-01-03", "a"), ("2099-01-10", "b")):
            self.req("/customers/1/order", {"channel": "line", "delivery_date": day, "delivery_type": "pickup", "q_country": "2", "token": token})
        con = db.connect(self.book)
        for cid, oid in ((1, 1), (2, 2)):
            con.execute("INSERT INTO bake_record (id, bake_cycle_id, style, batch_no, recorded_at) VALUES (?,?,'country',1,'x')", (cid, cid))
            con.execute("INSERT INTO bake_note (bake_record_id, field, note, noted_at) VALUES (?,'issues','n','x')", (cid,))
            con.execute("INSERT INTO packing (order_id, packed_at) VALUES (?, 'x')", (oid,))
        con.commit()
        con.close()

    def test_bake_goes_and_the_rest_stays(self):
        self.fill()
        html = self.req("/cycle/1/delete")[1]
        for text in ("1 order will be deleted too", "Ann</a>: 2 loaves", "1 container in the plan", "1 bake record"):
            self.assertIn(text, html)
        code, html = self.req("/cycle/1/delete", {})
        self.assertEqual(code, 400)
        self.assertIn("tick the box", html)
        self.assertEqual(len(self.rows("SELECT id FROM bake_cycle")), 2)
        self.assertEqual(self.req("/cycle/1/delete", {"orders": "1"})[0], 200)
        self.assertEqual(self.req("/cycle/1")[0], 404)
        for t in CHILDREN:
            self.assertEqual(self.rows(f'SELECT * FROM "{t}" WHERE bake_cycle_id=1'), [], t)
        self.assertEqual(self.rows("SELECT id FROM bake_cycle"), [(2,)])
        self.assertEqual(self.rows("SELECT bake_record_id FROM bake_note"), [(2,)])
        self.assertEqual(self.rows("SELECT order_id FROM packing"), [(2,)])
        self.assertEqual(self.rows("SELECT order_id FROM order_line"), [(2,)])
        self.assertEqual(self.rows("SELECT name FROM customer"), [("Ann",)])
        self.assertEqual(self.rows("PRAGMA foreign_key_check"), [])
        for path in ("/", "/orders", "/customers/1", "/history/country"):
            self.assertEqual(self.req(path)[0], 200)
        with self.assertRaises(sqlite3.IntegrityError):  # records are protected again
            self.rows("DELETE FROM bake_record")
        copy, = self.book.parent.glob("backups/before-delete-2099-01-03-*.db")
        self.assertEqual(db.counts(copy)["cycles"], 2)
        self.assertIn(copy.name, self.req("/backup")[1])
        self.req("/backup/restore/" + copy.name, {"sure": "yes"})
        self.assertEqual(len(self.rows("SELECT id FROM bake_cycle")), 2)

    def test_failure_changes_nothing(self):
        self.fill()
        con = db.connect(self.book)
        con.execute("CREATE TRIGGER stop BEFORE DELETE ON bake_cycle BEGIN SELECT RAISE(ABORT, 'stop'); END")
        con.commit()
        with self.assertRaises(sqlite3.IntegrityError):
            R.delete_cycle(con, 1)
        con.close()
        self.assertEqual(len(self.rows('SELECT id FROM "order"')), 2)
        self.assertEqual(len(self.rows("SELECT name FROM sqlite_master WHERE type='trigger' AND name LIKE 'bake_%_no_delete'")), 2)

    def test_empty_bake(self):
        self.req("/", {"bake_date": "2099-01-03"})
        self.assertIn("Nothing is planned or recorded", self.req("/cycle/1/delete")[1])
        self.assertEqual(self.req("/cycle/1/delete", {})[0], 200)
        self.assertEqual(self.req("/", {"bake_date": "2099-01-03"})[0], 200)  # the date is free again
