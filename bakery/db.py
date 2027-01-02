"""SQLite book: schema, opening rules, and the fixed Bangkok clock."""
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone

BKK = timezone(timedelta(hours=7))  # fixed offset: Windows Python ships no tz database
APP_ID = 0x534F5552  # marks books created by this app
STYLES = [("country", "Country loaf"), ("cranberry", "Cranberry"),
          ("multigrain", "Multi-grain"), ("cheese", "Mixed cheese")]
STYLE_NAME = dict(STYLES)


class BookError(Exception):
    """A message that is safe and useful to show on screen."""


def now():
    return datetime.now(BKK).replace(microsecond=0)


SCHEMA = """
CREATE TABLE style (code TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE bake_cycle (
  id INTEGER PRIMARY KEY,
  bake_date TEXT NOT NULL UNIQUE,            -- the Saturday
  mix_start TEXT NOT NULL DEFAULT '18:00',   -- Friday clock time
  created_at TEXT NOT NULL
);
-- One container = one batch = one style.
CREATE TABLE batch (
  bake_cycle_id INTEGER NOT NULL REFERENCES bake_cycle(id),
  batch_no INTEGER NOT NULL CHECK (batch_no BETWEEN 1 AND 4),
  style TEXT NOT NULL REFERENCES style(code),
  loaves INTEGER NOT NULL CHECK (loaves BETWEEN 1 AND 8),
  PRIMARY KEY (bake_cycle_id, batch_no)
);
CREATE TABLE cycle_style_count (
  bake_cycle_id INTEGER NOT NULL REFERENCES bake_cycle(id),
  style TEXT NOT NULL REFERENCES style(code),
  sold INTEGER, kept_home INTEGER,
  PRIMARY KEY (bake_cycle_id, style)
);
CREATE TABLE bake_record (
  id INTEGER PRIMARY KEY,
  bake_cycle_id INTEGER NOT NULL REFERENCES bake_cycle(id),
  style TEXT NOT NULL REFERENCES style(code),
  batch_no INTEGER,
  loaves_planned INTEGER, loaves_good INTEGER, loaves_reject INTEGER,
  levain_refresh_at TEXT, levain_stiff_at TEXT,
  mix1_at TEXT, mix2_at TEXT, fold1_at TEXT, fold2_at TEXT,
  lamination_at TEXT, coil_fold_at TEXT, bulk_end_at TEXT,
  preshape_at TEXT, shape_at TEXT, fridge_in_at TEXT, fridge_out_at TEXT,
  room_temp_c REAL, dough_temp_c REAL, oven_top_c INTEGER, oven_bottom_c INTEGER,
  bake_minutes INTEGER, loaf_weight_post_bake_g INTEGER,
  crust_score INTEGER CHECK (crust_score BETWEEN 1 AND 5),
  crumb_score INTEGER CHECK (crumb_score BETWEEN 1 AND 5),
  overall_score INTEGER CHECK (overall_score BETWEEN 1 AND 5),
  issues TEXT, feedback TEXT, photo_url TEXT,
  recorded_at TEXT NOT NULL,
  UNIQUE (bake_cycle_id, style)
);
CREATE TABLE bake_note (
  id INTEGER PRIMARY KEY,
  bake_record_id INTEGER NOT NULL REFERENCES bake_record(id),
  field TEXT NOT NULL, old_value TEXT, new_value TEXT,
  note TEXT NOT NULL, noted_at TEXT NOT NULL
);
CREATE TRIGGER bake_note_no_update BEFORE UPDATE ON bake_note
  BEGIN SELECT RAISE(ABORT, 'bake notes are append-only'); END;
CREATE TRIGGER bake_note_no_delete BEFORE DELETE ON bake_note
  BEGIN SELECT RAISE(ABORT, 'bake notes are append-only'); END;
CREATE TRIGGER bake_record_no_delete BEFORE DELETE ON bake_record
  BEGIN SELECT RAISE(ABORT, 'bake records are never deleted'); END;
CREATE TABLE stage_duration (
  stage TEXT PRIMARY KEY,
  minutes INTEGER NOT NULL CHECK (minutes >= 0),
  is_estimate INTEGER NOT NULL DEFAULT 1 CHECK (is_estimate IN (0,1)),
  updated_at TEXT NOT NULL
);
"""

# Version 2: recipes and the preparation sheet.
SCHEMA_2 = """
CREATE TABLE recipe_item (
  id INTEGER PRIMARY KEY,
  style TEXT NOT NULL REFERENCES style(code),
  sort INTEGER NOT NULL,
  ingredient TEXT NOT NULL,
  day TEXT NOT NULL CHECK (day IN ('prep','dough','bake')),
  grams_per_loaf REAL CHECK (grams_per_loaf > 0),   -- NULL = not known yet
  active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0,1))
);
-- Ingredient, loaves and guide are copied in, so a later recipe change cannot rewrite what was weighed.
CREATE TABLE prep_weight (
  bake_cycle_id INTEGER NOT NULL REFERENCES bake_cycle(id),
  batch_no INTEGER NOT NULL,
  recipe_item_id INTEGER NOT NULL REFERENCES recipe_item(id),
  style TEXT NOT NULL REFERENCES style(code),
  loaves INTEGER NOT NULL,
  ingredient TEXT NOT NULL,
  day TEXT NOT NULL,
  guide_g REAL, actual_g REAL,
  done INTEGER NOT NULL CHECK (done IN (0,1)),
  updated_at TEXT NOT NULL,
  PRIMARY KEY (bake_cycle_id, batch_no, recipe_item_id)
);
CREATE TABLE prep_task (
  bake_cycle_id INTEGER NOT NULL REFERENCES bake_cycle(id),
  task TEXT NOT NULL, done_at TEXT NOT NULL,
  PRIMARY KEY (bake_cycle_id, task)
);
"""

# Version 3: the stiff starter has its own recipe and weights.
SCHEMA_3 = """
CREATE TABLE starter_part (
  id INTEGER PRIMARY KEY,
  ingredient TEXT NOT NULL,
  parts REAL NOT NULL CHECK (parts > 0)
);
CREATE TABLE starter_setting (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  extra_percent REAL NOT NULL CHECK (extra_percent >= 0)
);
CREATE TABLE starter_weight (
  bake_cycle_id INTEGER NOT NULL REFERENCES bake_cycle(id),
  part_id INTEGER NOT NULL REFERENCES starter_part(id),
  ingredient TEXT NOT NULL,
  guide_g REAL, actual_g REAL,
  done INTEGER NOT NULL CHECK (done IN (0,1)),
  updated_at TEXT NOT NULL,
  PRIMARY KEY (bake_cycle_id, part_id)
);
INSERT INTO starter_part VALUES (1, 'Bread flour', 2), (2, 'Water', 1), (3, 'Levain', 1);
INSERT INTO starter_setting VALUES (1, 5);
"""

# Version 6: one bake record per container (it was one per style), Bake day settings, quality checks and photos.
SCHEMA_6 = """
CREATE TABLE bake_record_new (
  id INTEGER PRIMARY KEY,
  bake_cycle_id INTEGER NOT NULL REFERENCES bake_cycle(id),
  style TEXT NOT NULL REFERENCES style(code),
  batch_no INTEGER,                          -- NULL = the style is not in the plan
  loaves_planned INTEGER, loaves_good INTEGER, loaves_reject INTEGER,
  levain_refresh_at TEXT, levain_stiff_at TEXT,
  mix1_at TEXT, mix2_at TEXT, fold1_at TEXT, fold2_at TEXT,
  lamination_at TEXT, coil_fold_at TEXT, bulk_end_at TEXT,
  preshape_at TEXT, shape_at TEXT, fridge_in_at TEXT, fridge_out_at TEXT,
  room_temp_c REAL, dough_temp_c REAL, oven_top_c INTEGER, oven_bottom_c INTEGER,
  bake_minutes INTEGER, loaf_weight_post_bake_g INTEGER,
  crust_score INTEGER CHECK (crust_score BETWEEN 1 AND 5),
  crumb_score INTEGER CHECK (crumb_score BETWEEN 1 AND 5),
  overall_score INTEGER CHECK (overall_score BETWEEN 1 AND 5),
  issues TEXT, feedback TEXT, photo_url TEXT,
  recorded_at TEXT NOT NULL,
  sold INTEGER, kept_home INTEGER,
  UNIQUE (bake_cycle_id, batch_no)
);
INSERT INTO bake_record_new (id, bake_cycle_id, style, batch_no, loaves_planned, loaves_good, loaves_reject, levain_refresh_at, levain_stiff_at, mix1_at, mix2_at, fold1_at, fold2_at,
  lamination_at, coil_fold_at, bulk_end_at, preshape_at, shape_at, fridge_in_at, fridge_out_at, room_temp_c, dough_temp_c,
  oven_top_c, oven_bottom_c, bake_minutes, loaf_weight_post_bake_g, crust_score, crumb_score, overall_score, issues, feedback,
  photo_url, recorded_at, sold, kept_home)
  SELECT r.id, r.bake_cycle_id, r.style, r.batch_no, loaves_planned, loaves_good, loaves_reject, levain_refresh_at, levain_stiff_at, mix1_at, mix2_at, fold1_at, fold2_at,
  lamination_at, coil_fold_at, bulk_end_at, preshape_at, shape_at, fridge_in_at, fridge_out_at, room_temp_c, dough_temp_c,
  oven_top_c, oven_bottom_c, bake_minutes, loaf_weight_post_bake_g, crust_score, crumb_score, overall_score, issues, feedback,
  photo_url, recorded_at, c.sold, c.kept_home
  FROM bake_record r LEFT JOIN cycle_style_count c ON c.bake_cycle_id=r.bake_cycle_id AND c.style=r.style;
DROP TABLE bake_record;
DROP TABLE cycle_style_count;
ALTER TABLE bake_record_new RENAME TO bake_record;
CREATE TRIGGER bake_record_no_delete BEFORE DELETE ON bake_record
  BEGIN SELECT RAISE(ABORT, 'bake records are never deleted'); END;
CREATE TABLE bake_setting (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  preheat_minutes INTEGER NOT NULL, top_c INTEGER NOT NULL, bottom_c INTEGER NOT NULL,
  load_loaves INTEGER NOT NULL CHECK (load_loaves > 0), load_minutes INTEGER NOT NULL
);
INSERT INTO bake_setting VALUES (1, 60, 260, 260, 7, 45);
-- One row per loaf looked at. batch_no and style are copied in, so a later plan change cannot relabel it.
CREATE TABLE quality_check (
  id INTEGER PRIMARY KEY,
  bake_cycle_id INTEGER NOT NULL REFERENCES bake_cycle(id),
  batch_no INTEGER NOT NULL, style TEXT NOT NULL REFERENCES style(code),
  weight_g INTEGER,
  crust INTEGER CHECK (crust BETWEEN 1 AND 5),
  crumb INTEGER CHECK (crumb BETWEEN 1 AND 5),
  overall INTEGER CHECK (overall BETWEEN 1 AND 5),
  notes TEXT, created_at TEXT NOT NULL
);
CREATE TABLE quality_photo (
  id INTEGER PRIMARY KEY,
  check_id INTEGER NOT NULL REFERENCES quality_check(id),
  name TEXT NOT NULL UNIQUE,                 -- file in the photos folder beside the book
  added_at TEXT NOT NULL
);
"""

# Version 7: customers and orders. Names follow requirements section 3.
SCHEMA_7 = """
CREATE TABLE customer (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL, notes TEXT,
  merged_into INTEGER REFERENCES customer(id),   -- set when this was a second record of the same person
  created_at TEXT NOT NULL
);
CREATE TABLE customer_contact (
  id INTEGER PRIMARY KEY,
  customer_id INTEGER NOT NULL REFERENCES customer(id),
  kind TEXT NOT NULL CHECK (kind IN ('phone','line','facebook')),
  value TEXT NOT NULL
);
CREATE UNIQUE INDEX one_person_per_phone ON customer_contact (value) WHERE kind = 'phone';
CREATE TABLE customer_address (
  id INTEGER PRIMARY KEY,
  customer_id INTEGER NOT NULL REFERENCES customer(id),
  address TEXT NOT NULL,
  active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0,1))
);
CREATE TABLE "order" (
  id INTEGER PRIMARY KEY,
  customer_id INTEGER NOT NULL REFERENCES customer(id),
  bake_cycle_id INTEGER NOT NULL REFERENCES bake_cycle(id),
  channel TEXT NOT NULL CHECK (channel IN ('line','facebook','direct')),
  delivery_date TEXT NOT NULL,
  delivery_type TEXT NOT NULL CHECK (delivery_type IN ('pickup','dropoff','flash','jt','other')),
  address TEXT,                                  -- a copy, so a later address change cannot rewrite it
  tracking TEXT, notes TEXT,
  status TEXT NOT NULL CHECK (status IN ('confirmed','waiting','cancelled')),
  token TEXT NOT NULL UNIQUE,                    -- stops a double press saving twice
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE order_line (
  order_id INTEGER NOT NULL REFERENCES "order"(id),
  style TEXT NOT NULL REFERENCES style(code),
  qty INTEGER NOT NULL CHECK (qty > 0),
  PRIMARY KEY (order_id, style)
);
-- Loaves that orders put in the plan, so a cancellation takes out those and never the ones typed by hand.
CREATE TABLE plan_from_orders (
  bake_cycle_id INTEGER NOT NULL REFERENCES bake_cycle(id),
  style TEXT NOT NULL REFERENCES style(code),
  loaves INTEGER NOT NULL CHECK (loaves > 0),
  PRIMARY KEY (bake_cycle_id, style)
);
"""

# Version 8: prices and delivery fees, whole THB. An order keeps the prices it was saved with.
SCHEMA_8 = """
CREATE TABLE loaf_price (
  style TEXT PRIMARY KEY REFERENCES style(code),
  price INTEGER NOT NULL CHECK (price > 0)
);
INSERT INTO loaf_price VALUES ('country',230), ('cranberry',280), ('multigrain',280), ('cheese',300);
CREATE TABLE usual_fee (
  delivery_type TEXT PRIMARY KEY,
  fee INTEGER NOT NULL CHECK (fee >= 0)          -- no row: not set yet
);
ALTER TABLE order_line ADD COLUMN price INTEGER NOT NULL DEFAULT 0;
ALTER TABLE "order" ADD COLUMN delivery_fee INTEGER;
UPDATE order_line SET price = (SELECT p.price FROM loaf_price p WHERE p.style = order_line.style);
UPDATE "order" SET delivery_fee = 0 WHERE delivery_type = 'pickup';
"""
# Version 9: bike delivery, and one fee rule by number of loaves (owner, 2027-01-01) instead of a flat fee per delivery type.
# An order that had no fee yet gets the rule's fee; a fee already saved is kept.
SCHEMA_9 = """
CREATE TABLE fee_rule (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  base INTEGER NOT NULL CHECK (base >= 0),       -- THB for the first loaves
  covers INTEGER NOT NULL CHECK (covers > 0),    -- how many loaves the base pays for
  extra INTEGER NOT NULL CHECK (extra >= 0)      -- THB for each loaf after those
);
INSERT INTO fee_rule VALUES (1, 50, 2, 15);
CREATE TABLE order_new (
  id INTEGER PRIMARY KEY,
  customer_id INTEGER NOT NULL REFERENCES customer(id),
  bake_cycle_id INTEGER NOT NULL REFERENCES bake_cycle(id),
  channel TEXT NOT NULL CHECK (channel IN ('line','facebook','direct')),
  delivery_date TEXT NOT NULL,
  delivery_type TEXT NOT NULL CHECK (delivery_type IN ('pickup','dropoff','lalamove','grab','lineman','flash','jt','other')),
  address TEXT,                                  -- a copy, so a later address change cannot rewrite it
  tracking TEXT, notes TEXT,
  status TEXT NOT NULL CHECK (status IN ('confirmed','waiting','cancelled')),
  token TEXT NOT NULL UNIQUE,                    -- stops a double press saving twice
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  delivery_fee INTEGER NOT NULL CHECK (delivery_fee >= 0)
);
INSERT INTO order_new SELECT id, customer_id, bake_cycle_id, channel, delivery_date, delivery_type, address, tracking, notes, status,
  token, created_at, updated_at, COALESCE(delivery_fee, 50 + 15 * MAX(0,
    (SELECT COALESCE(SUM(l.qty), 0) FROM order_line l WHERE l.order_id = "order".id) - 2)) FROM "order";
DROP TABLE "order";
ALTER TABLE order_new RENAME TO "order";
DROP TABLE usual_fee;
"""
# Version 10: a bike order's fee can stay empty until the fare is known (owner, 2027-01-01). Saved fees are kept.
# A cycle's status can be moved ahead by hand.
SCHEMA_10 = """
CREATE TABLE order_new (
  id INTEGER PRIMARY KEY,
  customer_id INTEGER NOT NULL REFERENCES customer(id),
  bake_cycle_id INTEGER NOT NULL REFERENCES bake_cycle(id),
  channel TEXT NOT NULL CHECK (channel IN ('line','facebook','direct')),
  delivery_date TEXT NOT NULL,
  delivery_type TEXT NOT NULL CHECK (delivery_type IN ('pickup','dropoff','lalamove','grab','lineman','flash','jt','other')),
  address TEXT,                                  -- a copy, so a later address change cannot rewrite it
  tracking TEXT, notes TEXT,
  status TEXT NOT NULL CHECK (status IN ('confirmed','waiting','cancelled')),
  token TEXT NOT NULL UNIQUE,                    -- stops a double press saving twice
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  delivery_fee INTEGER CHECK (delivery_fee >= 0),  -- empty: the bike fare is not known yet
  CHECK (delivery_fee IS NOT NULL OR delivery_type IN ('lalamove','grab','lineman'))
);
ALTER TABLE bake_cycle ADD COLUMN status_by_hand TEXT
  CHECK (status_by_hand IN ('preparation','dough','baking','delivery','completed'));
INSERT INTO order_new SELECT * FROM "order";
DROP TABLE "order";
ALTER TABLE order_new RENAME TO "order";
"""
# Version 11: packing and handing over each order, and the shop address for labels (owner, 2027-01-01).
SCHEMA_11 = """
CREATE TABLE packing (
  order_id INTEGER PRIMARY KEY REFERENCES "order"(id),
  packed_at TEXT, sent_at TEXT,
  recheck INTEGER NOT NULL DEFAULT 0 CHECK (recheck IN (0,1)),  -- the order changed after it was packed
  CHECK (sent_at IS NULL OR packed_at IS NOT NULL)
);
CREATE TABLE shop (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  name TEXT NOT NULL, phone TEXT, address TEXT NOT NULL
);
"""
# Version 12: Facebook chats (R10, owner, 2027-01-01). No message text, no names of people and no key: those stay outside the book.
SCHEMA_12 = """
CREATE TABLE fb_page (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  page_id TEXT NOT NULL, name TEXT NOT NULL
);
CREATE TABLE fb_chat (
  chat_id TEXT PRIMARY KEY,
  customer_id INTEGER REFERENCES customer(id),
  order_id INTEGER REFERENCES "order"(id) ON DELETE SET NULL,
  cut_t INTEGER, cut_ids TEXT, cut_on TEXT,            -- messages up to here were deleted and must not come back
  cut_auto INTEGER NOT NULL DEFAULT 0 CHECK (cut_auto IN (0,1))
);
"""
# Version 13: one chat can have several orders (R11, owner, 2027-01-02). Which message belongs to which order stays outside the book.
SCHEMA_13 = """
CREATE TABLE fb_chat_new (
  chat_id TEXT PRIMARY KEY,
  customer_id INTEGER REFERENCES customer(id),
  cut_t INTEGER, cut_ids TEXT, cut_on TEXT,
  cut_auto INTEGER NOT NULL DEFAULT 0 CHECK (cut_auto IN (0,1))
);
INSERT INTO fb_chat_new SELECT chat_id, customer_id, cut_t, cut_ids, cut_on, cut_auto FROM fb_chat;
CREATE TABLE fb_chat_order (
  chat_id TEXT NOT NULL REFERENCES fb_chat(chat_id) ON DELETE CASCADE,
  order_id INTEGER NOT NULL REFERENCES "order"(id) ON DELETE CASCADE,
  PRIMARY KEY (chat_id, order_id)
);
INSERT INTO fb_chat_order SELECT chat_id, order_id FROM fb_chat WHERE order_id IS NOT NULL;
DROP TABLE fb_chat;
ALTER TABLE fb_chat_new RENAME TO fb_chat;
"""
# Version 14: a customer can have a nickname (owner, 2027-01-02).
SCHEMA_14 = "ALTER TABLE customer ADD COLUMN nickname TEXT"
VERSION = 14  # 4: flax corrected from 27 g to 17 g. 5: nuts and sesame are weighed and baked on the Dough day

# The owner's weights, 2027-01-01. style: (items replaced by these, [(matches, name, grams per loaf)])
OWNER_WEIGHTS = {
    "cranberry": ((), [("cranberr", "Cranberries, before soaking", 90.0)]),
    "multigrain": (("seeds",), [
        ("flax", "Flax seed, before soaking", 17.0),
        ("sunflower", "Sprouted sunflower, before soaking", 25.0),
        ("walnut|pecan", "Walnut and pecan, before baking", 30.0),
        ("sesame", "Black and white sesame, before baking", 13.0)]),
    "cheese": (("mixed cheese",), [
        ("cheddar", "Cheddar", 40.0), ("mozz", "Mozzarella", 40.0),
        ("parme", "Parmesan", 20.0), ("italian|herb", "Italian herbs", 3.0)]),
}


def apply_owner_weights(con):
    """Reuse matching rows, so weights already recorded stay attached and get marked for a check."""
    for style, (replaced, wanted) in OWNER_WEIGHTS.items():
        old = con.execute("SELECT * FROM recipe_item WHERE style=? AND active=1 ORDER BY sort, id", (style,)).fetchall()
        ids, gone = [], {r["id"] for r in old if r["ingredient"].casefold() in replaced}
        for pattern, name, grams in wanted:
            same = [r["id"] for r in old if r["id"] not in gone and re.search(pattern, r["ingredient"], re.I)]
            if same:
                con.execute("UPDATE recipe_item SET ingredient=?, grams_per_loaf=? WHERE id=?", (name, grams, same[0]))
                ids.append(same[0])
                gone.update(same)
            else:
                ids.append(con.execute("INSERT INTO recipe_item (style, sort, ingredient, day, grams_per_loaf) "
                                       "VALUES (?,0,?,'prep',?)", (style, name, grams)).lastrowid)
        con.executemany("UPDATE recipe_item SET active=0 WHERE id=?", [(i,) for i in gone if i not in ids])
        rest = [r for r in old if r["id"] not in gone]
        order = ([r["id"] for r in rest if r["day"] == "prep"] + ids + [r["id"] for r in rest if r["day"] != "prep"])
        con.executemany("UPDATE recipe_item SET sort=? WHERE id=?", [(n, i) for n, i in enumerate(order)])


def seed_recipes():
    """Requirements section 4, rule 7. None = the requirements give no weight."""
    extras = {"country": [], "cranberry": [("Cranberries", None)],
              "multigrain": [("Nuts (walnut, pecan)", 30.0), ("Seeds", None)],
              "cheese": [("Mixed cheese", None), ("Italian herbs", None)]}
    flour = {"country": (445.4, .725), "cranberry": (425.1, .725), "multigrain": (421.1, .743), "cheese": (421.1, .743)}
    for style, (f, hydration) in flour.items():
        water = f * hydration
        rows = [("Bread flour", f * .88, "prep"), ("Whole wheat flour", f * .12, "prep"), ("Salt", f * .02, "prep"),
                *[(name, g, "prep") for name, g in extras[style]],
                ("Stiff starter", f * .11, "dough"), ("Water, first part", water * .93, "dough"),
                ("Water, held back", water * .07, "dough")]
        for sort, (name, g, day) in enumerate(rows):
            yield style, sort, name, day, None if g is None else round(g, 1)


def check_book(path):
    """Raise unless path is a healthy book made by this app. Never writes."""
    try:
        con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            app_id = con.execute("PRAGMA application_id").fetchone()[0]
            version = con.execute("PRAGMA user_version").fetchone()[0]
            healthy = con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        finally:
            con.close()
    except sqlite3.DatabaseError as e:
        raise BookError(f"{path.name} is not a readable book ({e}).") from e
    if app_id != APP_ID:
        raise BookError(f"{path.name} was not created by this app (it may be the rc.5 book). "
                        "It has not been changed.")
    if version > VERSION:
        raise BookError(f"{path.name} was saved by a newer version of this app. It has not been changed.")
    if not healthy:
        raise BookError(f"{path.name} fails SQLite's integrity check.")


def connect(path):
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def migrate(path, keep_copy=True):
    """Bring an older book up to date, all or nothing. A copy of the old book is kept first."""
    con = connect(path)
    try:
        had = con.execute("PRAGMA user_version").fetchone()[0]
        if had >= VERSION:
            return
        if keep_copy:
            folder = path.parent / "backups"
            folder.mkdir(exist_ok=True)
            safe = sqlite3.connect(folder / f"before-upgrade-{now():%Y-%m-%d-%H%M%S}.db")
            try:
                con.backup(safe)
            finally:
                safe.close()
        con.isolation_level = None
        con.execute("PRAGMA foreign_keys = OFF")  # version 6 rebuilds a table that notes point to
        con.execute("BEGIN IMMEDIATE")
        try:
            if had < 2:
                for statement in SCHEMA_2.split(";\n"):
                    con.execute(statement)
                con.executemany("INSERT INTO recipe_item (style, sort, ingredient, day, grams_per_loaf) VALUES (?,?,?,?,?)",
                                list(seed_recipes()))
            if had < 3:
                for statement in SCHEMA_3.split(";\n"):
                    con.execute(statement)
                apply_owner_weights(con)
            if had < 4:
                con.execute("UPDATE recipe_item SET grams_per_loaf=17 WHERE style='multigrain' AND grams_per_loaf=27 "
                            "AND ingredient LIKE 'Flax%'")  # a weight the owner changed by hand is left alone
            if had < 5:
                con.execute("UPDATE recipe_item SET day='dough' WHERE style='multigrain' AND day='prep' AND "
                            "(ingredient LIKE '%walnut%' OR ingredient LIKE '%pecan%' OR ingredient LIKE '%sesame%')")
            if had < 6 <= VERSION:
                for statement in SCHEMA_6.split(";\n"):
                    if statement.strip():
                        con.execute(statement)
                if con.execute("PRAGMA foreign_key_check").fetchone():
                    raise BookError("The upgrade found records that do not match. The book has not been changed.")
            if had < 7 <= VERSION:
                for statement in SCHEMA_7.split(";\n"):
                    if statement.strip():
                        con.execute(statement)
            if had < 8 <= VERSION:
                for statement in SCHEMA_8.split(";\n"):
                    if statement.strip():
                        con.execute(statement)
            if had < 9 <= VERSION:
                for statement in SCHEMA_9.split(";\n"):
                    if statement.strip():
                        con.execute(statement)
                if con.execute("PRAGMA foreign_key_check").fetchone():
                    raise BookError("The upgrade found records that do not match. The book has not been changed.")
            if had < 10 <= VERSION:
                for statement in SCHEMA_10.split(";\n"):
                    if statement.strip():
                        con.execute(statement)
                if con.execute("PRAGMA foreign_key_check").fetchone():
                    raise BookError("The upgrade found records that do not match. The book has not been changed.")
            if had < 11 <= VERSION:
                for statement in SCHEMA_11.split(";\n"):
                    if statement.strip():
                        con.execute(statement)
            if had < 12 <= VERSION:
                for statement in SCHEMA_12.split(";\n"):
                    if statement.strip():
                        con.execute(statement)
            if had < 13 <= VERSION:
                for statement in SCHEMA_13.split(";\n"):
                    if statement.strip():
                        con.execute(statement)
                if con.execute("PRAGMA foreign_key_check").fetchone():
                    raise BookError("The upgrade found records that do not match. The book has not been changed.")
            if had < 14 <= VERSION:
                con.execute(SCHEMA_14)
            con.execute(f"PRAGMA user_version = {VERSION}")
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
    finally:
        con.close()


def init(path):
    from .schedule import DEFAULTS
    if path.exists():
        check_book(path)
        migrate(path)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".new")
    tmp.unlink(missing_ok=True)
    con = connect(tmp)
    con.executescript(SCHEMA)
    con.executemany("INSERT INTO style VALUES (?,?)", STYLES)
    stamp = now().isoformat()
    con.executemany("INSERT INTO stage_duration VALUES (?,?,1,?)",
                    [(s, m, stamp) for s, m in DEFAULTS.items()])
    con.execute(f"PRAGMA application_id = {APP_ID}")
    con.commit()
    con.close()
    migrate(tmp, keep_copy=False)
    os.replace(tmp, path)


def counts(path):
    """Row counts used to prove a restore. None = that table is not part of this book."""
    con = connect(path)
    try:
        have = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        names = [("orders", "order"), ("customers", "customer"), ("cycles", "bake_cycle"),
                 ("bake records", "bake_record"), ("correction notes", "bake_note"),
                 ("ingredient weights", "prep_weight"), ("stiff starter weights", "starter_weight"),
                 ("quality checks", "quality_check"), ("photos", "quality_photo"), ("packed orders", "packing")]
        return {label: con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] if t in have else None
                for label, t in names}
    finally:
        con.close()
