"""R1: cycles, plans and the bake log."""
from datetime import date, datetime, timedelta

from . import db
from .db import BKK, BookError, STYLE_NAME

# name: (label, kind, low, high)
FIELDS = {
    "levain_refresh_at": ("Levain refreshed (Fri)", "time", 0, 0),
    "levain_stiff_at": ("Stiff levain made (Fri)", "time", 0, 0),
    "mix1_at": ("Mix 1", "time", 0, 0),
    "mix2_at": ("Mix 2", "time", 0, 0),
    "fold1_at": ("Fold, step 4", "time", 0, 0),
    "coil_fold_at": ("Coil fold, step 4", "time", 0, 0),
    "fold2_at": ("Fold, step 5", "time", 0, 0),
    "lamination_at": ("Lamination", "time", 0, 0),
    "bulk_end_at": ("Bulk ended", "time", 0, 0),
    "preshape_at": ("Preshape", "time", 0, 0),
    "shape_at": ("Final shape", "time", 0, 0),
    "fridge_in_at": ("Into fridge", "time", 0, 0),
    "fridge_out_at": ("Out of fridge (Sat)", "time", 0, 0),
    "room_temp_c": ("Room °C", "real", 0, 60),
    "dough_temp_c": ("Dough °C", "real", 0, 60),
    "oven_top_c": ("Oven top °C", "int", 0, 400),
    "oven_bottom_c": ("Oven bottom °C", "int", 0, 400),
    "bake_minutes": ("Bake minutes", "int", 0, 240),
    "loaf_weight_post_bake_g": ("Baked loaf weight, g", "int", 0, 3000),
    "loaves_good": ("Good loaves baked", "int", 0, 28),
    "loaves_reject": ("Rejected loaves", "int", 0, 28),
    "sold": ("Sold", "int", 0, 24),
    "kept_home": ("Kept at home", "int", 0, 28),
    "crust_score": ("Crust", "score", 1, 5),
    "crumb_score": ("Crumb", "score", 1, 5),
    "overall_score": ("Overall", "score", 1, 5),
    "issues": ("Issues", "text", 0, 0),
    "feedback": ("Feedback", "text", 0, 0),
}
COUNT_FIELDS = ("sold", "kept_home")
NOT_NEEDED = {"levain_refresh_at", "levain_stiff_at", "issues", "feedback"}


def label(field, style):
    # The data model has one coil_fold_at column, but country coils at steps 4 and 5.
    if field == "fold2_at" and style == "country":
        return "Coil fold, step 5"
    return FIELDS[field][0]


def fields_for(style):
    hide = "fold1_at" if style == "country" else "coil_fold_at"
    return [f for f in FIELDS if f != hide]


# ---- cycles and plan ----

def suggest_date():
    today = db.now().date()
    planning = date(2027, 1, 16)  # owner's planning assumption, requirements section 7 Q3
    return planning if planning >= today else today + timedelta(days=(5 - today.weekday()) % 7)


def add_cycle(con, text):
    try:
        d = date.fromisoformat(text)
    except ValueError:
        raise BookError("Enter the bake date.") from None
    if d.weekday() != 5:
        raise BookError(f"{d} is a {d:%A}. Enter the Saturday of the bake.")
    if con.execute("SELECT 1 FROM bake_cycle WHERE bake_date=?", (str(d),)).fetchone():
        raise BookError(f"There is already a cycle for {d}.")
    return con.execute("INSERT INTO bake_cycle (bake_date, created_at) VALUES (?,?)",
                       (str(d), db.now().isoformat())).lastrowid


def cycle(con, cid):
    return con.execute("SELECT * FROM bake_cycle WHERE id=?", (cid,)).fetchone()


def is_past(cyc):
    """Past once the Sunday handover day is over."""
    return db.now().date() > date.fromisoformat(cyc["bake_date"]) + timedelta(days=1)


def batches(con, cid):
    return con.execute("SELECT * FROM batch WHERE bake_cycle_id=? ORDER BY batch_no", (cid,)).fetchall()


def planned(con, cid, style):
    """(first batch number, loaves), or (None, None) when the style is not planned."""
    mine = [b for b in batches(con, cid) if b["style"] == style]
    return (mine[0]["batch_no"], sum(b["loaves"] for b in mine)) if mine else (None, None)


def save_plan(con, cyc, mix_start, slots):
    """slots: {batch_no: (style, loaves_text)}; style '' = container not used."""
    if is_past(cyc):
        raise BookError("This cycle is past, so its plan can no longer change.")
    try:
        mix_start = datetime.strptime(mix_start, "%H:%M").strftime("%H:%M")
    except ValueError:
        raise BookError("Enter the mix start as a clock time.") from None
    rows = []
    for no, (style, loaves) in slots.items():
        if not style:
            continue
        if style not in STYLE_NAME:
            raise BookError("Unknown style.")
        n = parse("loaves", loaves, "int", 1, 8, f"Loaves in container {no}")
        if n is None:
            raise BookError(f"Enter the loaves in container {no}.")
        rows.append((cyc["id"], no, style, n))
    total = sum(r[3] for r in rows)
    if total > 28:
        raise BookError(f"{total} loaves is over the oven ceiling of 28.")
    con.execute("UPDATE bake_cycle SET mix_start=? WHERE id=?", (mix_start, cyc["id"]))
    con.execute("DELETE FROM batch WHERE bake_cycle_id=?", (cyc["id"],))
    con.executemany("INSERT INTO batch VALUES (?,?,?,?)", rows)
    for style in STYLE_NAME:  # a log started before the plan changed follows the plan
        con.execute("UPDATE bake_record SET batch_no=?, loaves_planned=? WHERE bake_cycle_id=? AND style=?",
                    (*planned(con, cyc["id"], style), cyc["id"], style))


# ---- values ----

def parse(field, text, kind, lo, hi, name, bake_date=None):
    text = text.replace("\r\n", "\n").strip()
    if not text:
        return None
    if kind == "text":
        return text
    if kind == "time":
        try:
            t = datetime.strptime(text, "%H:%M").time()
        except ValueError:
            raise BookError(f"{name}: enter a clock time such as 18:15.") from None
        # Levain is Friday, fridge-out is Saturday, everything else is the Friday night.
        friday = field.startswith("levain") or (field != "fridge_out_at" and t.hour >= 12)
        day = date.fromisoformat(bake_date) - timedelta(days=friday)
        return datetime.combine(day, t, BKK).isoformat()
    try:
        v = float(text) if kind == "real" else int(text)
    except ValueError:
        raise BookError(f"{name}: enter a {'number' if kind == 'real' else 'whole number'}.") from None
    if not lo <= v <= hi:
        raise BookError(f"{name}: must be between {lo} and {hi}.")
    return v


def show(field, v):
    if v is None:
        return ""
    if FIELDS[field][1] == "time":
        return v[11:16]
    return f"{v:g}" if isinstance(v, float) else str(v)


def typed(field, text):
    """Notes store text; turn a stored value back into its real type."""
    kind = FIELDS[field][1]
    if text is None or kind in ("time", "text"):
        return text
    return float(text) if kind == "real" else int(text)


def load(con, cid, style):
    """Original values, notes, and current values (original + latest correction)."""
    rec = con.execute("SELECT * FROM bake_record WHERE bake_cycle_id=? AND style=?", (cid, style)).fetchone()
    cnt = con.execute("SELECT * FROM cycle_style_count WHERE bake_cycle_id=? AND style=?", (cid, style)).fetchone()
    original = {}
    for f in FIELDS:
        row = cnt if f in COUNT_FIELDS else rec
        original[f] = row[f] if row else None
    notes = con.execute("SELECT * FROM bake_note WHERE bake_record_id=? ORDER BY id",
                        (rec["id"],)).fetchall() if rec else []
    current = dict(original)
    for n in notes:
        current[n["field"]] = typed(n["field"], n["new_value"])
    missing = [f for f in fields_for(style) if f not in NOT_NEEDED and current[f] is None]
    trio = [current[f] for f in ("loaves_good", "sold", "kept_home")]
    return {"record": rec, "original": original, "current": current, "notes": notes, "missing": missing,
            "status": "not started" if rec is None else "partial" if missing else "complete",
            "unaccounted": None if None in trio else trio[0] - trio[1] - trio[2]}


def check_sold(con, cid):
    total = sum(load(con, cid, s)["current"]["sold"] or 0 for s in STYLE_NAME)
    if total > 24:
        raise BookError(f"Sold adds up to {total} across the four styles; the limit is 24.")


def save(con, cyc, style, form):
    """Write only fields the user changed. o_<field> carries what the screen showed."""
    cid, state = cyc["id"], load(con, cyc["id"], style)
    past, is_new = is_past(cyc), state["record"] is None
    changes = {}
    for f in fields_for(style):
        new, seen = (form.get(k, "").replace("\r\n", "\n").strip() for k in (f, "o_" + f))
        if f not in form or new == seen:
            continue
        _, kind, lo, hi = FIELDS[f]
        v = parse(f, new, kind, lo, hi, label(f, style), cyc["bake_date"])
        if v == state["current"][f]:
            continue
        if past and state["current"][f] is not None:
            raise BookError(f"{label(f, style)} is already recorded for a past bake. Use Correct instead.")
        changes[f] = v
    if not changes:
        return
    stamp = db.now().isoformat()
    if is_new:
        con.execute("INSERT INTO bake_record (bake_cycle_id, style, batch_no, loaves_planned, recorded_at) "
                    "VALUES (?,?,?,?,?)", (cid, style, *planned(con, cid, style), stamp))
    con.execute("INSERT OR IGNORE INTO cycle_style_count (bake_cycle_id, style) VALUES (?,?)", (cid, style))
    rid = con.execute("SELECT id FROM bake_record WHERE bake_cycle_id=? AND style=?", (cid, style)).fetchone()[0]
    for f, v in changes.items():  # f comes from FIELDS, never from the request
        table = "cycle_style_count" if f in COUNT_FIELDS else "bake_record"
        con.execute(f"UPDATE {table} SET {f}=? WHERE bake_cycle_id=? AND style=?", (v, cid, style))
        if past and not is_new:
            con.execute("INSERT INTO bake_note (bake_record_id, field, new_value, note, noted_at) "
                        "VALUES (?,?,?,?,?)", (rid, f, str(v), "Blank filled in after the bake", stamp))
    check_sold(con, cid)


def correct(con, cyc, style, field, text, note):
    state = load(con, cyc["id"], style)
    if field not in fields_for(style) or state["current"][field] is None:
        raise BookError("There is no recorded value to correct.")
    if not note.strip():
        raise BookError("Say why the value is being corrected.")
    _, kind, lo, hi = FIELDS[field]
    v = parse(field, text, kind, lo, hi, label(field, style), cyc["bake_date"])
    if v is None:
        raise BookError("Enter the corrected value.")
    old = state["current"][field]
    if v == old:
        raise BookError("That is the value already recorded.")
    con.execute("INSERT INTO bake_note (bake_record_id, field, old_value, new_value, note, noted_at) "
                "VALUES (?,?,?,?,?,?)", (state["record"]["id"], field, str(old), str(v), note.strip(),
                                         db.now().isoformat()))
    check_sold(con, cyc["id"])


# ---- history ----

def history(con, style, limit=3):
    """Newest first. Each delta compares with the next older bake."""
    cycles = con.execute("SELECT c.* FROM bake_cycle c JOIN bake_record r ON r.bake_cycle_id=c.id "
                         "WHERE r.style=? ORDER BY c.bake_date DESC LIMIT ?", (style, limit)).fetchall()
    bakes = [{"cycle": c, **load(con, c["id"], style)} for c in cycles]
    for b, older in zip(bakes, bakes[1:] + [None]):
        b["delta"] = {f: delta(f, b, older) for f in FIELDS} if older else {}
    return bakes


def delta(field, new, old):
    kind = FIELDS[field][1]
    a, b = new["current"][field], old["current"][field]
    if kind == "text" or a is None or b is None:
        return None
    if kind == "time":
        gap = datetime.fromisoformat(a) - datetime.fromisoformat(b)
        gap -= date.fromisoformat(new["cycle"]["bake_date"]) - date.fromisoformat(old["cycle"]["bake_date"])
        return f"{gap.total_seconds() / 60:+.0f} min"
    unit = (" °C" if field.endswith("_c") else " pt" if kind == "score" else
            " min" if field == "bake_minutes" else " g" if field.endswith("_g") else "")
    return f"{round(a - b, 1):+g}{unit}"
