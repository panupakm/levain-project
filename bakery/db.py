"""SQLite book: schema, opening rules, and the fixed Bangkok clock."""
import os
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


def check_book(path):
    """Raise unless path is a healthy book made by this app. Never writes."""
    try:
        con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            app_id = con.execute("PRAGMA application_id").fetchone()[0]
            healthy = con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        finally:
            con.close()
    except sqlite3.DatabaseError as e:
        raise BookError(f"{path.name} is not a readable book ({e}).") from e
    if app_id != APP_ID:
        raise BookError(f"{path.name} was not created by this app (it may be the rc.5 book). "
                        "It has not been changed.")
    if not healthy:
        raise BookError(f"{path.name} fails SQLite's integrity check.")


def connect(path):
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def init(path):
    from .schedule import DEFAULTS
    if path.exists():
        check_book(path)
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
    os.replace(tmp, path)


def counts(path):
    """Row counts used to prove a restore. None = that table is not part of this book."""
    con = connect(path)
    try:
        have = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        names = [("orders", "order"), ("customers", "customer"), ("cycles", "bake_cycle"),
                 ("bake records", "bake_record"), ("correction notes", "bake_note")]
        return {label: con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] if t in have else None
                for label, t in names}
    finally:
        con.close()
