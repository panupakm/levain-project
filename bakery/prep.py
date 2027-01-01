"""Preparation sheet: recipes, guide weights, and what was actually weighed."""
import math
import re
from datetime import date, datetime, timedelta

from . import db, records as R, schedule as S
from .db import BookError, STYLE_NAME

# day: (tab label, days before the bake Saturday)
DAYS = {"prep": ("Preparation", 2), "dough": ("Dough", 1), "bake": ("Bake", 0)}


def day_date(cyc, day):
    return date.fromisoformat(cyc["bake_date"]) - timedelta(days=DAYS[day][1])


def today_tab(cyc):
    """The Friday session runs past midnight, so a new day starts at 06:00 here."""
    today = (db.now() - timedelta(hours=6)).date()
    return next((d for d in DAYS if today <= day_date(cyc, d)), "bake")


# ---- weights ----

def guide(grams_per_loaf, loaves):
    if grams_per_loaf is None:
        return None
    g = grams_per_loaf * loaves
    return float(round(g)) if g >= 100 else round(g, 1)


def show(v):
    return "" if v is None else f"{v:,.1f}".removesuffix(".0")


def parse_weight(text, name, hi):
    text = text.strip()
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", text):
        text = text.replace(",", "")
    v = R.parse("", text, "real", 0.1, hi, name)
    return None if v is None else round(v, 1)


# ---- recipes ----

def recipe(con, style):
    return con.execute("SELECT * FROM recipe_item WHERE style=? AND active=1 ORDER BY sort, id", (style,)).fetchall()


def save_recipe(con, style, rows):
    """rows: [(id or None, ingredient, grams_text, day, remove)] in display order."""
    known, seen = {r["id"] for r in recipe(con, style)}, set()
    for sort, (iid, name, grams, day, remove) in enumerate(rows):
        name = " ".join(name.split())
        if iid is not None and iid not in known:
            raise BookError("This recipe changed on another screen. Reload the page and try again.")
        if remove:
            if iid is not None:
                con.execute("UPDATE recipe_item SET active=0 WHERE id=?", (iid,))
            continue
        if not name:
            if iid is None and not grams.strip():
                continue  # unused "add" row
            raise BookError("Enter a name for every ingredient, or tick Remove.")
        if name.casefold() in seen:
            raise BookError(f"{name} is in this recipe twice.")
        seen.add(name.casefold())
        if day not in DAYS:
            raise BookError("Choose a day for every ingredient.")
        g = parse_weight(grams, name, 3000)
        if iid is None:
            con.execute("INSERT INTO recipe_item (style, sort, ingredient, day, grams_per_loaf) VALUES (?,?,?,?,?)",
                        (style, sort, name, day, g))
        else:
            con.execute("UPDATE recipe_item SET sort=?, ingredient=?, day=?, grams_per_loaf=? WHERE id=?",
                        (sort, name, day, g, iid))


# ---- stiff starter ----

def starter_recipe(con):
    return (con.execute("SELECT * FROM starter_part ORDER BY id").fetchall(),
            con.execute("SELECT extra_percent FROM starter_setting").fetchone()[0])


def save_starter(con, extra, parts):
    """parts: {id: text}"""
    pct = R.parse("", extra, "real", 0, 100, "Buffer")
    if pct is None:
        raise BookError("Buffer: enter a percentage, or 0 for none.")
    con.execute("UPDATE starter_setting SET extra_percent=?", (round(pct, 1),))
    for p in starter_recipe(con)[0]:
        v = parse_weight(parts.get(p["id"], ""), p["ingredient"], 100)
        if v is None:
            raise BookError(f"{p['ingredient']}: enter how many parts to use.")
        con.execute("UPDATE starter_part SET parts=? WHERE id=?", (v, p["id"]))


def starter_split(need, parts, extra):
    """{part id: grams}. Each is rounded up to a whole gram, so the total never falls short."""
    whole = sum(p["parts"] for p in parts)
    return {p["id"]: float(math.ceil(round(need * (1 + extra / 100) * p["parts"] / whole, 6))) for p in parts}


def starter(con, cyc):
    """What the doughs need and what to weigh for it. None = no recipe in the plan uses starter."""
    need = sum(guide(i["grams_per_loaf"], b["loaves"]) or 0 for b in R.batches(con, cyc["id"])
               for i in recipe(con, b["style"]) if re.search("starter|levain", i["ingredient"], re.I))
    if not need:
        return None
    parts, extra = starter_recipe(con)
    grams = starter_split(need, parts, extra)
    return {"need": round(need, 1), "extra": extra, "parts": parts, "grams": grams, "total": sum(grams.values()),
            "levain": sum(grams[p["id"]] for p in parts if p["ingredient"] == "Levain")}


def starter_note(s):
    """The one line that explains where the starter weights come from."""
    return (f"{show(s['need'])} g for the doughs + {show(s['extra'])}% buffer, mixed "
            f"{' : '.join(show(p['parts']) for p in s['parts'])} "
            f"({' : '.join(p['ingredient'].lower() for p in s['parts'])}).")


def starter_group(con, cyc):
    recs = {r["part_id"]: r for r in
            con.execute("SELECT * FROM starter_weight WHERE bake_cycle_id=? ORDER BY part_id", (cyc["id"],))}
    if R.is_past(cyc):
        rows = [sheet_row(i, r["ingredient"], r["guide_g"], r) for i, r in recs.items()]
        return {"batch": 0, "title": "Stiff starter", "note": "", "style": "starter", "rows": rows} if rows else None
    s = starter(con, cyc)
    if not s:
        return None
    return {"batch": 0, "title": f"Stiff starter: make {show(s['total'])} g", "note": starter_note(s), "style": "starter",
            "rows": [sheet_row(p["id"], p["ingredient"], s["grams"][p["id"]], recs.get(p["id"])) for p in s["parts"]]}


# ---- the sheet ----

def sheet_row(item, name, g, rec):
    moved = bool(rec and rec["actual_g"] is not None and rec["guide_g"] != g)
    return {"item": item, "name": name, "guide": g, "actual": rec["actual_g"] if rec else None,
            "old_guide": rec["guide_g"] if moved else None, "moved": moved,
            "done": bool(rec and rec["done"] and not moved)}


def loaves_text(n):
    return f"{n} {'loaf' if n == 1 else 'loaves'}"


def weights(con, cyc):
    """{day: {"groups": [...], "left": [...]}}. left = weighed, but no longer in the plan."""
    out = {d: {"groups": [], "left": []} for d in DAYS}
    recs = {(r["batch_no"], r["recipe_item_id"]): r for r in
            con.execute("SELECT * FROM prep_weight WHERE bake_cycle_id=? ORDER BY batch_no, rowid", (cyc["id"],))}
    past = R.is_past(cyc)
    used = set()
    for b in R.batches(con, cyc["id"]):
        rows = {d: [] for d in DAYS}
        for it in recipe(con, b["style"]):
            key = (b["batch_no"], it["id"])
            rec, g = recs.get(key), guide(it["grams_per_loaf"], b["loaves"])
            if past:  # a later recipe change must not rewrite an old sheet
                continue
            used.add(key)
            rows[it["day"]].append(sheet_row(it["id"], it["ingredient"], g, rec))
        if past:
            for (no, iid), r in recs.items():
                if no == b["batch_no"] and r["style"] == b["style"]:
                    used.add((no, iid))
                    rows[r["day"]].append(sheet_row(iid, r["ingredient"], r["guide_g"], r))
        for d in DAYS:
            if rows[d]:
                out[d]["groups"].append({
                    "batch": b["batch_no"], "style": b["style"], "note": "", "rows": rows[d],
                    "title": f"Container {b['batch_no']}: {STYLE_NAME[b['style']]}, {loaves_text(b['loaves'])}"})
    for key, r in recs.items():
        if key not in used and r["actual_g"] is not None:
            out[r["day"]]["left"].append(r)
    first = starter_group(con, cyc)
    if first:
        out["dough"]["groups"].insert(0, first)
    return out


# ---- Dough day steps, one per container ----

def _midnight(cyc):
    return datetime.combine(day_date(cyc, "dough"), datetime.min.time(), db.BKK)


def _plan_and_done(con, cyc):
    """(planned rows, {(batch, step): minute it was finished, counted from Friday 00:00})"""
    minutes = {r["stage"]: r["minutes"] for r in con.execute("SELECT stage, minutes FROM stage_duration")}
    rows = S.build({b["batch_no"]: b["style"] for b in R.batches(con, cyc["id"])}, minutes, cyc["mix_start"])
    saved = {r["task"]: r["done_at"] for r in
             con.execute("SELECT task, done_at FROM prep_task WHERE bake_cycle_id=?", (cyc["id"],))}
    done = {}
    for r in rows:
        at = saved.get(step_key(r["batch"], r["step"]))
        if at:
            done[r["batch"], r["step"]] = int((datetime.fromisoformat(at) - _midnight(cyc)).total_seconds() // 60)
    return rows, done


def step_key(batch, step):
    return f"b{batch}-step{step}"


def steps(con, cyc):
    """Every step of every container, in time order, with the time it should now happen."""
    rows, done = _plan_and_done(con, cyc)
    due = {} if R.is_past(cyc) else S.project(rows, done)
    out = []
    for r in rows:
        k = r["batch"], r["step"]
        start, end = due.get(k, (None, None))
        mark = "" if r["known"] else "~"
        if k in done:
            when, late = "", done[k] - r["end"]
        else:
            when, late = ("" if start is None else mark + S.clock(start)), (0 if start is None else start - r["start"])
        out.append({"key": step_key(*k), "batch": r["batch"], "style": r["style"], "step": r["step"],
                    "name": f"{r['step']}. {r['action']}",
                    "text": f"Container {r['batch']}, {STYLE_NAME[r['style']]}: {r['step']}. {r['action']}",
                    "action": r["action"], "mark": mark, "done_min": done.get(k), "takes": r["end"] - r["start"],
                    "when": f"done {S.clock(done[k])}" if k in done else when, "due": when, "start": start, "end": end,
                    "late": late, "plan": S.clock(r["end"] if k in done else r["start"]),
                    "at": S.clock(done[k]) if k in done else "", "done": k in done})
    return sorted(out, key=lambda x: (done.get((x["batch"], x["step"]), x["start"] or 0), x["step"]))


def step_summary(con, cyc):
    """What to do next in each container, and when the last dough reaches the fridge."""
    rows, done = _plan_and_done(con, cyc)
    todo = sorted((x for x in steps(con, cyc) if x["start"] is not None), key=lambda x: (x["start"], x["step"]))
    nxt = {}
    for x in todo:
        nxt.setdefault(x["batch"], x)
    ends = [x["end"] for x in todo] + list(done.values())
    return {"next": list(nxt.values()), "todo": todo, "finish": max(ends, default=None), "planned": S.finish(rows)}


def finish_if_done(con, cyc, job, minutes):
    """When the last dough would reach the fridge if this job finished at each of these minutes. Saves nothing."""
    rows, done = _plan_and_done(con, cyc)
    out = []
    for m in minutes:
        then = {**done, (job["batch"], job["step"]): m}
        out.append(max([end for _, end in S.project(rows, then).values()] + list(then.values())))
    return out


def set_step(con, cyc, key, what, text, tick):
    """Ticking records the time now. Typing a time records that time. Clearing either undoes the step."""
    _open(cyc)
    rows, done = _plan_and_done(con, cyc)
    row = next((r for r in rows if step_key(r["batch"], r["step"]) == key), None)
    if not row:
        raise BookError("The plan changed. Reload the page.")
    k, text = (row["batch"], row["step"]), text.strip()
    if (what == "actual" and not text) or (what != "actual" and not tick):
        con.execute("DELETE FROM prep_task WHERE bake_cycle_id=? AND task=?", (cyc["id"], key))
        return
    if what != "actual":
        if k in done:
            return  # a repeated tick keeps the first time
        text = f"{db.now():%H:%M}"
    at = clock_text(text)
    since = int((db.now() - _midnight(cyc)).total_seconds() // 60)
    # The session crosses midnight, so take the day that puts this clock time closest to when it was due.
    near = S.project(rows, {a: b for a, b in done.items() if a != k}).get(k, (row["start"], row["end"]))[1]
    at = min((at + d * 1440 for d in (-1, 0, 1, 2)), key=lambda v: abs(v - near))
    if what != "actual" and since >= 0:
        at = since  # Done means now, however late it is
    when = _midnight(cyc) + timedelta(minutes=at)
    if what == "actual" and db.now() >= _midnight(cyc) and when > db.now():
        raise BookError(f"{S.clock(at)} has not happened yet. Enter when the step was finished.")
    for (batch, step), other in done.items():
        if batch == k[0] and (step < k[1] and other > at or step > k[1] and other < at):
            side = "before" if step < k[1] else "after"
            raise BookError(f"Step {step} of this container was done at {S.clock(other)}, so step {k[1]} cannot be "
                            f"done {side} that, at {S.clock(at)}. Type the right time.")
    con.execute("INSERT OR REPLACE INTO prep_task VALUES (?,?,?)", (cyc["id"], key, when.isoformat()))


def undo_step(con, cyc, key, stamp):
    """Take back a step saved a moment ago, but only if nobody has changed it since."""
    _open(cyc)
    if not stamp or saved_tasks(con, cyc).get(key) != stamp:
        raise BookError("This step was changed on another screen, so nothing was undone. Check it under All steps.")
    batch, step = next((k for k in _plan_and_done(con, cyc)[1] if step_key(*k) == key), (0, 0))
    if any(b == batch and n > step for b, n in _plan_and_done(con, cyc)[1]):
        raise BookError("A later step of this container is already finished, so nothing was undone. Check it under All steps.")
    con.execute("DELETE FROM prep_task WHERE bake_cycle_id=? AND task=?", (cyc["id"], key))


STEP_FIELD = {1: ("mix1_at",), 2: ("mix2_at",), 4: ("fold1_at",), 5: ("fold2_at",), 6: ("lamination_at",),
              7: ("preshape_at",), 8: ("shape_at", "fridge_in_at")}


def saved_tasks(con, cyc):
    return {r["task"]: r["done_at"] for r in con.execute("SELECT task, done_at FROM prep_task WHERE bake_cycle_id=?", (cyc["id"],))}


def step_times(con, cyc, b):
    """{bake record field: time} for one container, from the steps ticked on the sheets."""
    done, out = saved_tasks(con, cyc), {}
    for step, fields in STEP_FIELD.items():
        if step_key(b["batch_no"], step) in done:
            for f in ("coil_fold_at",) if step == 4 and b["style"] == "country" else fields:
                out[f] = done[step_key(b["batch_no"], step)]
    first = next((x["no"] for x in loads(con, cyc) if any(c[0] == b["batch_no"] for c in x["from"])), None)
    if f"bake{first}-out" in done:
        out["fridge_out_at"] = done[f"bake{first}-out"]
    for key in ("levain_refresh", "levain_stiff"):
        if done.get(key, "")[:10] == str(day_date(cyc, "dough")):  # ticked on another day, so not the real time
            out[key + "_at"] = done[key]
    return out


# ---- Bake day ----

def bake_setting(con):
    return con.execute("SELECT * FROM bake_setting").fetchone()


def loads(con, cyc):
    """Oven loads in container order: [{"no", "loaves", "from": [(batch, style, loaves)]}]"""
    size, out = bake_setting(con)["load_loaves"], []
    for b in R.batches(con, cyc["id"]):
        left = b["loaves"]
        while left:
            if not out or out[-1]["loaves"] == size:
                out.append({"no": len(out) + 1, "loaves": 0, "from": []})
            n = min(left, size - out[-1]["loaves"])
            out[-1]["loaves"] += n
            out[-1]["from"].append((b["batch_no"], b["style"], n))
            left -= n
    return out


def bake_steps(con, cyc):
    """Preheat, then each load: out of the fridge, then baked. Each time follows from the last real one."""
    s, done, past = bake_setting(con), saved_tasks(con, cyc), R.is_past(cyc)
    rows = []

    def add(key, name, due, guess, note=""):
        at = datetime.fromisoformat(done[key]) if key in done else None
        when = "" if at or not due or past else ("~" if guess else "") + f"{due:%H:%M}"
        rows.append({"key": key, "name": name, "text": name, "note": note, "due": when, "batch": 0, "late": 0, "plan": "",
                     "when": f"done {at:%H:%M}" if at else when, "at": f"{at:%H:%M}" if at else "", "done": bool(at),
                     "time": at or due})
        return at or due

    wait = timedelta(minutes=s["preheat_minutes"])
    long = f"{s['preheat_minutes'] // 60} hour{'s' if s['preheat_minutes'] >= 120 else ''}" if s["preheat_minutes"] % 60 == 0 \
        and s["preheat_minutes"] else f"{s['preheat_minutes']} minutes"
    on = datetime.fromisoformat(done["bake-on"]) if "bake-on" in done else None
    add("bake-on", f"Preheat top and bottom deck for {long}", None, False,
        f"Top {s['top_c']} °C, bottom {s['bottom_c']} °C. " + (f"Ready at {on + wait:%H:%M}" if on else "Tick when you turn it on"))
    due, guess = on and on + wait, False
    for x in loads(con, cyc):
        what = ", ".join(f"{n} {STYLE_NAME[style]} (container {no})" for no, style, n in x["from"])
        out = add(f"bake{x['no']}-out", f"Load {x['no']}: take {loaves_text(x['loaves'])} out of the fridge", due, guess, what)
        due = add(f"bake{x['no']}-done", f"Load {x['no']}: bake, then take out of the oven",
                  out and out + timedelta(minutes=s["load_minutes"]), True)
        guess = f"bake{x['no']}-done" not in done
    return rows


def clock_text(text):
    m = re.fullmatch(r"(\d{1,2})[:.]?(\d{2})", text)
    if not m or int(m[1]) > 23 or int(m[2]) > 59:
        raise BookError("Enter the time as hours and minutes, such as 19:05 or 1905.")
    return int(m[1]) * 60 + int(m[2])


def set_bake_step(con, cyc, key, what, text, tick):
    _open(cyc)
    rows = bake_steps(con, cyc)
    at = next((i for i, r in enumerate(rows) if r["key"] == key), None)
    if at is None:
        raise BookError("The plan changed. Reload the page.")
    text = text.strip()
    if (what == "actual" and not text) or (what != "actual" and not tick):
        con.execute("DELETE FROM prep_task WHERE bake_cycle_id=? AND task=?", (cyc["id"], key))
        return
    if what != "actual":
        if rows[at]["done"]:
            return  # a repeated tick keeps the first time
        text = f"{db.now():%H:%M}"
    day = datetime.combine(day_date(cyc, "bake"), datetime.min.time(), db.BKK)
    # A bake can run past midnight, so take the day that puts this clock time closest to when it was due.
    near = rows[at]["time"] or (db.now() if timedelta(0) <= db.now() - day < timedelta(hours=30) else day + timedelta(hours=12))
    when = min((day + timedelta(days=d, minutes=clock_text(text)) for d in (-1, 0, 1)), key=lambda v: abs(v - near))
    if what == "actual" and db.now() >= day and when > db.now():
        raise BookError(f"{when:%H:%M} has not happened yet. Enter when it was done.")
    for i, r in enumerate(rows):
        if r["done"] and i != at and (r["time"] > when if i < at else r["time"] < when):
            raise BookError(f"“{r['name']}” was done at {r['at']}, so this cannot be {'before' if i < at else 'after'} that, "
                            f"at {when:%H:%M}. Type the right time.")
    con.execute("INSERT OR REPLACE INTO prep_task VALUES (?,?,?)", (cyc["id"], key, when.isoformat()))


def nut_tasks(con, cyc, rows, t):
    """One baking task per multi-grain container, due before its inclusions go in."""
    out, past = [], R.is_past(cyc)
    for b in R.batches(con, cyc["id"]):
        if b["style"] != "multigrain":
            continue
        what = [f"{it['ingredient'].split(',')[0]} {show(g)} g" if g is not None else it["ingredient"].split(",")[0]
                for it in recipe(con, b["style"])
                if it["day"] == "dough" and re.search("walnut|pecan|sesame", it["ingredient"], re.I)
                for g in [guide(it["grams_per_loaf"], b["loaves"])]]
        add = next((x for x in rows if x["batch"] == b["batch_no"] and x["step"] == 3), None)
        by = f" by {add['due']}" if add and add["due"] else ""
        detail = "" if past else f", and cool them before Inclusions{by}: {', '.join(what)}"
        x = t(f"b{b['batch_no']}-nuts", f"Bake the nuts and sesame for container {b['batch_no']}{detail}")
        if x["done"] if past else what:
            out.append({**x, "live": True})
    return out


def tasks(con, cyc):
    """{day: {"before": [...], "after": [...]}}; before/after = relative to the weighing tables."""
    done = {r["task"] for r in con.execute("SELECT task FROM prep_task WHERE bake_cycle_id=?", (cyc["id"],))}

    def t(key, text, when=""):
        return {"key": key, "text": text, "when": when, "done": key in done}

    s = None if R.is_past(cyc) else starter(con, cyc)  # a past sheet shows only what was recorded
    ready = f": have at least {show(s['levain'])} g ready for the stiff starter" if s else ""
    make = f": {show(s['total'])} g" if s else ""
    rows = steps(con, cyc)
    return {"prep": {"before": [], "after": []},
            "dough": {"before": [t("levain_refresh", f"Refresh the levain{ready}"),
                                 t("levain_stiff", f"Make the stiff starter{make}"),
                                 *nut_tasks(con, cyc, rows, t)],
                      "after": rows},
            "bake": {"before": [], "after": bake_steps(con, cyc)}}


def progress(w, t):
    """{day: (done, total)}"""
    out = {}
    for d in DAYS:
        rows = [r for g in w[d]["groups"] for r in g["rows"]] + t[d]["before"] + t[d]["after"]
        out[d] = (sum(r["done"] for r in rows), len(rows))
    return out


def _open(cyc):
    if R.is_past(cyc):
        raise BookError("This bake is past, so its preparation sheet can no longer change.")


def set_task(con, cyc, key, done):
    _open(cyc)
    if key not in {x["key"] for d in tasks(con, cyc).values() for part in d.values() for x in part}:
        raise BookError("That task is no longer on the sheet. Reload the page.")
    if done:
        con.execute("INSERT OR IGNORE INTO prep_task VALUES (?,?,?)", (cyc["id"], key, db.now().isoformat()))
    else:
        con.execute("DELETE FROM prep_task WHERE bake_cycle_id=? AND task=?", (cyc["id"], key))


def settle(name, g, what, actual_text, tick):
    """(actual grams, done) after a weight was typed or a box was tapped."""
    actual = parse_weight(actual_text, name, 30000)
    if what == "actual":
        return actual, actual is not None
    if tick and actual is None:
        if g is None:
            raise BookError("No guide weight is set. Type the weight you used.")
        return g, True
    if not tick and actual == g:
        actual = None  # it only came from the tick
    return actual, tick


def set_weight(con, cyc, batch_no, item, what, actual_text, tick):
    """batch_no 0 is the stiff starter. what: 'actual' (a weight was typed) or 'done' (the box was tapped).

    Typing a weight ticks the row. Ticking an empty row records the guide weight."""
    _open(cyc)
    if batch_no == 0:
        s = starter(con, cyc)
        part = next((p for p in s["parts"] if p["id"] == item), None) if s else None
        if not part:
            raise BookError("The plan or recipe changed. Reload the page.")
        g = s["grams"][item]
        actual, done = settle(part["ingredient"], g, what, actual_text, tick)
        con.execute("INSERT OR REPLACE INTO starter_weight VALUES (?,?,?,?,?,?,?)",
                    (cyc["id"], item, part["ingredient"], g, actual, int(done), db.now().isoformat()))
        return
    b = con.execute("SELECT * FROM batch WHERE bake_cycle_id=? AND batch_no=?", (cyc["id"], batch_no)).fetchone()
    it = con.execute("SELECT * FROM recipe_item WHERE id=? AND active=1", (item,)).fetchone()
    if not b or not it or it["style"] != b["style"]:
        raise BookError("The plan or recipe changed. Reload the page.")
    g = guide(it["grams_per_loaf"], b["loaves"])
    actual, done = settle(it["ingredient"], g, what, actual_text, tick)
    con.execute("INSERT OR REPLACE INTO prep_weight VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (cyc["id"], batch_no, item, b["style"], b["loaves"], it["ingredient"], it["day"], g, actual,
                 int(done), db.now().isoformat()))


def plain_text(cyc, day, w, t):
    d = day_date(cyc, day)
    out = [f"{DAYS[day][0].upper()}  {d:%a %Y-%m-%d}", ""]
    line = lambda x: f"[{'x' if x['done'] else ' '}] {x['text']}" + (f": {x['note']}" if x.get("note") else "") + (f"  {x['when']}" if x["when"] else "")
    out += [line(x) for x in t[day]["before"]]
    for g in w[day]["groups"]:
        out += ["", g["title"], *([g["note"]] if g["note"] else [])]
        for r in g["rows"]:
            used = f"  used {show(r['actual'])} g" if r["actual"] is not None else ""
            weight = f"{show(r['guide'])} g" if r["guide"] is not None else "not set"
            out.append(f"[{'x' if r['done'] else ' '}] {r['name']:<38} {weight:>9}{used}")
    out += ["", *[line(x) for x in t[day]["after"]]]
    return "\n".join(out).strip()
