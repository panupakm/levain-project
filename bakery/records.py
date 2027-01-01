"""R1: cycles, plans and the bake record of each container.

A record is named by a key: "b2" is container 2, a plain number is the id of a record whose style is not in the plan."""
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
    "sold": ("Sold", "int", 0, 32),
    "kept_home": ("Kept at home", "int", 0, 28),
    "crust_score": ("Crust", "score", 1, 5),
    "crumb_score": ("Crumb", "score", 1, 5),
    "overall_score": ("Overall", "score", 1, 5),
    "issues": ("Issues", "text", 0, 0),
    "feedback": ("Feedback", "text", 0, 0),
}
NOT_NEEDED = {"levain_refresh_at", "levain_stiff_at", "bulk_end_at", "issues", "feedback"}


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
        raise BookError(f"There is already a bake for {d}.")
    return con.execute("INSERT INTO bake_cycle (bake_date, created_at) VALUES (?,?)",
                       (str(d), db.now().isoformat())).lastrowid


def cycle(con, cid):
    return con.execute("SELECT * FROM bake_cycle WHERE id=?", (cid,)).fetchone()


def contents(con, cid):
    """What would go with this bake: [(words, count)], only what is there."""
    n = lambda sql: con.execute(sql, (cid,)).fetchone()[0]
    out = [("containers in the plan", n("SELECT COUNT(*) FROM batch WHERE bake_cycle_id=?")),
           ("finished steps", n("SELECT COUNT(*) FROM prep_task WHERE bake_cycle_id=?")),
           ("weighed ingredients", n("SELECT COUNT(*) FROM prep_weight WHERE bake_cycle_id=?") + n("SELECT COUNT(*) FROM starter_weight WHERE bake_cycle_id=?")),
           ("bake records", n("SELECT COUNT(*) FROM bake_record WHERE bake_cycle_id=?")),
           ("quality checks", n("SELECT COUNT(*) FROM quality_check WHERE bake_cycle_id=?"))]
    return [(words, k) for words, k in out if k]


def delete_cycle(con, cid):
    """The bake and everything that belongs to it. Customers, recipes and prices stay. The caller keeps a copy of the book first.

    Bake records and notes are protected by triggers; they are lifted for this one transaction only."""
    if not con.in_transaction:
        con.execute("BEGIN IMMEDIATE")
    guards = con.execute("SELECT name, sql FROM sqlite_master WHERE type='trigger' AND name IN ('bake_note_no_delete', 'bake_record_no_delete')").fetchall()
    for g in guards:
        con.execute(f'DROP TRIGGER "{g["name"]}"')
    for table, key, parent in (("bake_note", "bake_record_id", "bake_record"), ("quality_photo", "check_id", "quality_check"),
                               ("order_line", "order_id", "order"), ("packing", "order_id", "order")):
        con.execute(f'DELETE FROM {table} WHERE {key} IN (SELECT id FROM "{parent}" WHERE bake_cycle_id=?)', (cid,))
    for table in ("bake_record", "quality_check", "order", "plan_from_orders", "prep_weight", "starter_weight", "prep_task", "batch"):
        con.execute(f'DELETE FROM "{table}" WHERE bake_cycle_id=?', (cid,))
    con.execute("DELETE FROM bake_cycle WHERE id=?", (cid,))
    for g in guards:
        con.execute(g["sql"])


def is_past(cyc):
    """Past once the Sunday handover day is over."""
    return db.now().date() > date.fromisoformat(cyc["bake_date"]) + timedelta(days=1)


def batches(con, cid):
    return con.execute("SELECT * FROM batch WHERE bake_cycle_id=? ORDER BY batch_no", (cid,)).fetchall()


def key_of(rec):
    return f"b{rec['batch_no']}" if rec["batch_no"] else str(rec["id"])


def keys(con, cid):
    """Every container in the plan, then any record whose style is no longer in the plan."""
    return [f"b{b['batch_no']}" for b in batches(con, cid)] + [
        str(r["id"]) for r in con.execute("SELECT id FROM bake_record WHERE bake_cycle_id=? AND batch_no IS NULL ORDER BY id", (cid,))]


def save_plan(con, cyc, mix_start, slots, by_orders=False):
    """slots: {batch_no: (style, loaves_text)}; style '' = container not used."""
    if is_past(cyc) and batches(con, cyc["id"]):  # a past bake can still be entered once
        raise BookError("This bake is past, so its plan can no longer change.")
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
    con.execute("UPDATE bake_cycle SET mix_start=? WHERE id=?", (mix_start, cyc["id"]))
    con.execute("DELETE FROM batch WHERE bake_cycle_id=?", (cyc["id"],))
    con.executemany("INSERT INTO batch VALUES (?,?,?,?)", rows)
    if not by_orders:  # loaves the user took out by hand are no longer there for a cancellation to take out
        for r in con.execute("SELECT * FROM plan_from_orders WHERE bake_cycle_id=?", (cyc["id"],)).fetchall():
            left = min(r["loaves"], sum(n for _, _, s, n in rows if s == r["style"]))
            con.execute("DELETE FROM plan_from_orders WHERE bake_cycle_id=? AND style=?", (cyc["id"], r["style"]))
            if left:
                con.execute("INSERT INTO plan_from_orders VALUES (?,?,?)", (cyc["id"], r["style"], left))
    # A record started before the plan changed follows its bread to the container that now holds it.
    recs = con.execute("SELECT id, style, batch_no FROM bake_record WHERE bake_cycle_id=? ORDER BY batch_no IS NULL, batch_no",
                       (cyc["id"],)).fetchall()
    con.execute("UPDATE bake_record SET batch_no=NULL, loaves_planned=NULL WHERE bake_cycle_id=?", (cyc["id"],))
    free = {no: (style, n) for _, no, style, n in rows}
    place = {r["id"]: r["batch_no"] for r in recs if free.get(r["batch_no"], ("",))[0] == r["style"]}
    for r in recs:
        no = place.get(r["id"]) or next((n for n in free if free[n][0] == r["style"] and n not in place.values()), None)
        if no:
            place[r["id"]] = no
            con.execute("UPDATE bake_record SET batch_no=?, loaves_planned=? WHERE id=?", (no, free[no][1], r["id"]))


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


def load(con, cyc, key):
    """Original values, notes, and current values (original + latest correction). None = no such record.

    Step times and loaf scores are not stored twice: they are read from the steps and the quality checks."""
    from . import prep as P, quality as Q
    b = None
    if key.startswith("b"):
        b = con.execute("SELECT * FROM batch WHERE bake_cycle_id=? AND batch_no=?", (cyc["id"], key[1:])).fetchone()
        rec = con.execute("SELECT * FROM bake_record WHERE bake_cycle_id=? AND batch_no=?", (cyc["id"], key[1:])).fetchone()
    else:
        rec = con.execute("SELECT * FROM bake_record WHERE bake_cycle_id=? AND id=? AND batch_no IS NULL", (cyc["id"], key)).fetchone()
    if not (b if key.startswith("b") else rec):
        return None
    style = (b or rec)["style"]
    derived = {**P.step_times(con, cyc, b), **Q.averages(con, cyc["id"], b["batch_no"], style)} if b else {}
    original = {f: derived.get(f, rec[f] if rec else None) for f in FIELDS}
    notes = con.execute("SELECT * FROM bake_note WHERE bake_record_id=? ORDER BY id",
                        (rec["id"],)).fetchall() if rec else []
    current = dict(original)
    for n in notes:
        current[n["field"]] = typed(n["field"], n["new_value"])
    missing = [f for f in fields_for(style) if f not in NOT_NEEDED and current[f] is None]
    trio = [current[f] for f in ("loaves_good", "sold", "kept_home")]
    return {"key": key, "batch": b["batch_no"] if b else None, "style": style, "record": rec, "derived": derived,
            "loaves": b["loaves"] if b else None, "original": original, "current": current, "notes": notes, "missing": missing,
            "status": "not started" if all(v is None for v in current.values()) else "partial" if missing else "complete",
            "unaccounted": None if None in trio else trio[0] - trio[1] - trio[2]}


def check_sold(con, cyc):
    total = sum(load(con, cyc, k)["current"]["sold"] or 0 for k in keys(con, cyc["id"]))
    if total > 32:
        raise BookError(f"Sold adds up to {total} across the containers; the most a bake holds is 32.")


def record_id(con, cyc, state):
    if state["record"]:
        return state["record"]["id"]
    return con.execute("INSERT INTO bake_record (bake_cycle_id, style, batch_no, loaves_planned, recorded_at) VALUES (?,?,?,?,?)",
                       (cyc["id"], state["style"], state["batch"], state["loaves"], db.now().isoformat())).lastrowid


def save(con, cyc, key, form):
    """Write only fields the user changed. o_<field> carries what the screen showed."""
    state = load(con, cyc, key)
    if not state:
        raise BookError("The plan changed. Reload the page.")
    style, past, is_new = state["style"], is_past(cyc), state["record"] is None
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
        if f in state["derived"]:
            raise BookError(f"{label(f, style)} comes from the steps or the quality checks. Change it there.")
        changes[f] = v
    if not changes:
        return
    rid = record_id(con, cyc, state)
    for f, v in changes.items():  # f comes from FIELDS, never from the request
        con.execute(f"UPDATE bake_record SET {f}=? WHERE id=?", (v, rid))
        if past and not is_new:
            con.execute("INSERT INTO bake_note (bake_record_id, field, new_value, note, noted_at) "
                        "VALUES (?,?,?,?,?)", (rid, f, str(v), "Blank filled in after the bake", db.now().isoformat()))
    check_sold(con, cyc)


def set_one(con, cyc, key, field, text):
    """One value typed on a sheet, which saves by itself; empty clears it."""
    if is_past(cyc):
        raise BookError("This bake is past, so its sheet can no longer change.")
    state = load(con, cyc, key)
    if not state or field not in fields_for(state["style"]):
        raise BookError("The plan changed. Reload the page.")
    save(con, cyc, key, {field: text, "o_" + field: show(field, state["current"][field])})


def correct(con, cyc, key, field, text, note):
    state = load(con, cyc, key)
    style = state["style"]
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
                "VALUES (?,?,?,?,?,?)", (record_id(con, cyc, state), field, str(old), str(v), note.strip(),
                                         db.now().isoformat()))
    check_sold(con, cyc)


# ---- history ----

def history(con, style, limit=3):
    """One entry per container, newest first, for the last few bakes. Each delta compares with the next entry."""
    bakes, seen = [], 0
    for c in con.execute("SELECT * FROM bake_cycle ORDER BY bake_date DESC").fetchall():
        mine = [s for s in (load(con, c, k) for k in keys(con, c["id"])) if s["style"] == style and s["status"] != "not started"]
        bakes += [{"cycle": c, **s} for s in mine]
        seen += bool(mine)
        if seen == limit:
            break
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
