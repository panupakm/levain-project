"""Preparation sheet: recipes, guide weights, and what was actually weighed."""
import re
from datetime import date, timedelta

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


# ---- the sheet ----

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
            moved = bool(rec and rec["actual_g"] is not None and rec["guide_g"] != g)
            rows[it["day"]].append({
                "item": it["id"], "name": it["ingredient"], "guide": g,
                "actual": rec["actual_g"] if rec else None, "old_guide": rec["guide_g"] if moved else None,
                "moved": moved, "done": bool(rec and rec["done"] and not moved)})
        if past:
            for (no, iid), r in recs.items():
                if no == b["batch_no"] and r["style"] == b["style"]:
                    used.add((no, iid))
                    rows[r["day"]].append({"item": iid, "name": r["ingredient"], "guide": r["guide_g"],
                                           "actual": r["actual_g"], "old_guide": None, "moved": False,
                                           "done": bool(r["done"])})
        for d in DAYS:
            if rows[d]:
                out[d]["groups"].append({"batch": b["batch_no"], "style": b["style"], "loaves": b["loaves"], "rows": rows[d]})
    for key, r in recs.items():
        if key not in used and r["actual_g"] is not None:
            out[r["day"]]["left"].append(r)
    return out


def tasks(con, cyc):
    """{day: {"before": [...], "after": [...]}}; before/after = relative to the weighing tables."""
    plan = R.batches(con, cyc["id"])
    done = {r["task"] for r in con.execute("SELECT task FROM prep_task WHERE bake_cycle_id=?", (cyc["id"],))}
    total = sum(b["loaves"] for b in plan)

    def t(key, text, when=""):
        return {"key": key, "text": text, "when": when, "done": key in done}

    # The levain to have ready is whatever the recipes call starter or levain.
    need = sum(guide(i["grams_per_loaf"], b["loaves"]) or 0 for b in plan for i in recipe(con, b["style"])
               if re.search("starter|levain", i["ingredient"], re.I))
    minutes = {r["stage"]: r["minutes"] for r in con.execute("SELECT stage, minutes FROM stage_duration")}
    rows = S.build({b["batch_no"]: b["style"] for b in plan}, minutes, cyc["mix_start"])
    names = {1: "Mix 1", 2: "Mix 2", 3: "Inclusions", 4: "Folds, step 4", 5: "Folds, step 5",
             6: "Lamination", 7: "Preshape", 8: "Final shape, then fridge"}
    steps = []
    for no, name in names.items():
        mine = [r for r in rows if r["step"] == no]
        if mine:
            mark = "" if all(r["known"] for r in mine) else "~"
            steps.append(t(f"step{no}", name, f"{mark}{S.clock(mine[0]['start'])}–{S.clock(mine[-1]['end'])}"))
    loads = [t("load1", f"Bake load 1: {min(total, 14)} loaves" if total > 14 else f"Bake: {total} loaves")]
    if total > 14:
        loads.append(t("load2", f"Bake load 2: {total - 14} loaves"))
    return {"prep": {"before": [], "after": []},
            "dough": {"before": [t("levain_refresh", "Refresh the levain"),
                                 t("levain_stiff", "Make the stiff levain" +
                                   (f": {show(round(need, 1))} g needed in total" if need else ""))],
                      "after": steps},
            "bake": {"before": [t("oven", "Heat the oven"), t("fridge_out", "Take the loaves out of the fridge"), *loads],
                     "after": [t("log", "Count the loaves and fill in the bake log")]}}


def progress(w, t):
    """{day: (done, total)}"""
    out = {}
    for d in DAYS:
        rows = [r for g in w[d]["groups"] for r in g["rows"]] + t[d]["before"] + t[d]["after"]
        out[d] = (sum(r["done"] for r in rows), len(rows))
    return out


def _open(cyc):
    if R.is_past(cyc):
        raise BookError("This cycle is past, so its preparation sheet can no longer change.")


def set_task(con, cyc, key, done):
    _open(cyc)
    if key not in {x["key"] for d in tasks(con, cyc).values() for part in d.values() for x in part}:
        raise BookError("That task is no longer on the sheet. Reload the page.")
    if done:
        con.execute("INSERT OR IGNORE INTO prep_task VALUES (?,?,?)", (cyc["id"], key, db.now().isoformat()))
    else:
        con.execute("DELETE FROM prep_task WHERE bake_cycle_id=? AND task=?", (cyc["id"], key))


def set_weight(con, cyc, batch_no, item, what, actual_text, tick):
    """what: 'actual' (a weight was typed) or 'done' (the box was tapped).

    Typing a weight ticks the row. Ticking an empty row records the guide weight."""
    _open(cyc)
    b = con.execute("SELECT * FROM batch WHERE bake_cycle_id=? AND batch_no=?", (cyc["id"], batch_no)).fetchone()
    it = con.execute("SELECT * FROM recipe_item WHERE id=? AND active=1", (item,)).fetchone()
    if not b or not it or it["style"] != b["style"]:
        raise BookError("The plan or recipe changed. Reload the page.")
    g = guide(it["grams_per_loaf"], b["loaves"])
    actual = parse_weight(actual_text, it["ingredient"], 30000)
    if what == "actual":
        done = actual is not None
    else:
        done = tick
        if tick and actual is None:
            if g is None:
                raise BookError("No guide weight is set. Type the weight you used.")
            actual = g
        elif not tick and actual == g:
            actual = None  # it only came from the tick
    con.execute("INSERT OR REPLACE INTO prep_weight VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (cyc["id"], batch_no, item, b["style"], b["loaves"], it["ingredient"], it["day"], g, actual,
                 int(done), db.now().isoformat()))


def plain_text(cyc, day, w, t):
    d = day_date(cyc, day)
    out = [f"{DAYS[day][0].upper()}  {d:%a %Y-%m-%d}", ""]
    line = lambda x: f"[{'x' if x['done'] else ' '}] {x['text']}" + (f"  {x['when']}" if x["when"] else "")
    out += [line(x) for x in t[day]["before"]]
    for g in w[day]["groups"]:
        out += ["", f"B{g['batch']} {STYLE_NAME[g['style']]}, {g['loaves']} loaves"]
        for r in g["rows"]:
            used = f"  used {show(r['actual'])} g" if r["actual"] is not None else ""
            weight = f"{show(r['guide'])} g" if r["guide"] is not None else "not set"
            out.append(f"[{'x' if r['done'] else ' '}] {r['name']:<26} {weight:>9}{used}")
    out += ["", *[line(x) for x in t[day]["after"]]]
    return "\n".join(out).strip()
