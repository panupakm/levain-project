"""HTML screens. GET handlers take (app, con, args, form, error) and return HTML;
POST handlers take (app, con, args, form) and return the address to go to next."""
import json
from datetime import date, timedelta
from html import escape
from urllib.parse import quote

from . import __version__, db, records as R, schedule as S
from .backup import KEEP
from .db import BookError, STYLE_NAME


class NotFound(Exception):
    pass


def e(v):
    return escape(str(v), quote=True)


def page(title, body):
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(title)}</title>
<link rel="stylesheet" href="/style.css"><script src="/app.js" defer></script>
<nav><a href="/">Cycles</a><a href="/history/country">History</a><a href="/recipes/country">Recipes</a><a href="/durations">Durations</a><a href="/backup">Backup</a></nav>
<main>{body}</main></html>"""


def flag(text):
    return f'<p class="flag" role="alert">{e(text)}</p>' if text else ""


def dates(cyc):
    sat = date.fromisoformat(cyc["bake_date"])
    fri = sat - timedelta(days=1)
    return f"{fri:%a} {fri.day} {fri:%b} to {sat:%a} {sat.day} {sat:%b %Y}"


def get_cycle(con, cid):
    c = R.cycle(con, int(cid))
    if not c:
        raise NotFound
    return c


def need_style(style):
    if style not in STYLE_NAME:
        raise NotFound


def style_tabs(base, style):
    return '<div class="tabs">' + "".join(
        f'<a href="{base}/{s}"{" aria-current=page" if s == style else ""}>{e(n)}</a>'
        for s, n in STYLE_NAME.items()) + "</div>"


# ---- cycles and plan ----

def home(app, con, args, form, err):
    rows = ""
    for c in con.execute("SELECT * FROM bake_cycle ORDER BY bake_date DESC").fetchall():
        done = sum(R.load(con, c["id"], s)["status"] == "complete" for s in STYLE_NAME)
        rows += (f'<div class="row"><a href="/cycle/{c["id"]}">{e(dates(c))}</a>'
                 f'<span class="dim">{done} of 4 styles fully logged</span></div>')
    return page("Cycles", f"""<h1>Bake cycles</h1>{flag(err)}{rows or '<p>No cycles yet. Add the Saturday you bake.</p>'}
<h2>Add a cycle</h2><form method="post"><div class="row"><label for="d">Bake Saturday</label>
<input id="d" type="date" name="bake_date" required value="{e(form.get('bake_date', R.suggest_date()))}"><button>Add cycle</button></div></form>
<p class="dim">Version {e(__version__)}</p>""")


def home_post(app, con, args, form):
    return f"/cycle/{R.add_cycle(con, form.get('bake_date', ''))}"


def cycle_page(app, con, args, form, err):
    c = get_cycle(con, args[0])
    cid = c["id"]
    plan = {b["batch_no"]: b for b in R.batches(con, cid)}
    logs = ""
    for s, name in STYLE_NAME.items():
        st = R.load(con, cid, s)
        u = st["unaccounted"]
        logs += (f'<div class="row"><a href="/cycle/{cid}/log/{s}">{e(name)}</a>'
                 f'<span class="{"tag" if st["status"] == "partial" else "dim"}">{st["status"].capitalize()}</span>'
                 + (f'<span class="tag">{u} unaccounted</span>' if u else "") + "</div>")
    if R.is_past(c):
        planner = "".join(f'<div class="row"><span>Container {n}</span><span>{e(STYLE_NAME[b["style"]])}, {b["loaves"]} loaves</span></div>'
                          for n, b in plan.items()) or "<p>No plan was entered.</p>"
    else:
        planner = '<form method="post">'
        for n in range(1, 5):
            b = plan.get(n)
            chosen = form.get(f"s{n}", b["style"] if b else "")
            loaves = form.get(f"n{n}", b["loaves"] if b else "")
            opts = "".join(f'<option value="{s}"{" selected" if s == chosen else ""}>{e(nm)}</option>'
                           for s, nm in [("", "Not used"), *STYLE_NAME.items()])
            planner += (f'<div class="row plan"><label for="s{n}">Container {n}</label><select id="s{n}" name="s{n}">{opts}</select>'
                        f'<input type="number" min="1" max="8" name="n{n}" aria-label="Loaves in container {n}" placeholder="Loaves" value="{e(loaves)}"></div>')
        planner += (f'<div class="row"><label for="m">Friday mix starts</label><input id="m" type="time" name="mix_start" required '
                    f'value="{e(form.get("mix_start", c["mix_start"]))}"></div><p><button>Save and show preparation</button></p></form>')
    total = sum(b["loaves"] for b in plan.values())
    over = flag(f"{total} loaves planned. That is more than 24 to sell plus 2 for home.") if total > 26 else ""
    links = (f'<p><a class="button" href="/cycle/{cid}/prep">Preparation sheet</a> '
             f'<a class="button quiet" href="/cycle/{cid}/schedule">Friday schedule</a></p>') if plan else ""
    log_part = f"<h2>Bake log</h2>{logs}"
    plan_part = (f'<h2>Plan: {total} loaves</h2><p class="dim">Enter the style and loaves for each container, in mixing order. '
                 f"One style per container, up to 8 loaves.</p>{over}{planner}")
    return page(dates(c), f"""<h1>{e(dates(c))}</h1>{flag(err)}
{links}{log_part + plan_part if plan else plan_part + log_part}""")


def cycle_post(app, con, args, form):
    c = get_cycle(con, args[0])
    R.save_plan(con, c, form.get("mix_start", ""),
                {n: (form.get(f"s{n}", ""), form.get(f"n{n}", "")) for n in range(1, 5)})
    return f"/cycle/{c['id']}" + ("/prep" if R.batches(con, c["id"]) else "")


# ---- R2 schedule ----

def stages(con):
    return {r["stage"]: r for r in con.execute("SELECT * FROM stage_duration")}


def schedule_page(app, con, args, form, err):
    c = get_cycle(con, args[0])
    rows = S.build({b["batch_no"]: b["style"] for b in R.batches(con, c["id"])},
                   {k: r["minutes"] for k, r in stages(con).items()}, c["mix_start"])
    if not rows:
        return page("Friday schedule", '<h1>Friday schedule</h1><p>Nothing is planned yet. '
                    f'<a href="/cycle/{c["id"]}">Choose a style for each container</a> first.</p>')
    end = S.finish(rows)
    body = "".join(f'<tr><td>{"" if r["known"] else "~"}{S.clock(r["start"])}–{S.clock(r["end"])}<td>B{r["batch"]}'
                   f'<td>{e(STYLE_NAME[r["style"]])}<td>{r["step"]}. {e(r["action"])}</tr>' for r in rows)
    guess = "" if all(r["known"] for r in rows) else '<p class="dim">~ uses a placeholder duration. Check it against your process.</p>'
    return page("Friday schedule", f"""<h1>Friday schedule, {e(dates(c))}</h1>
<p>Last dough in the fridge at <strong>{S.clock(end)}</strong>.</p>{flag("This finishes after 02:30.") if end > S.LATEST else ""}
<table class="times"><thead><tr><th>Time<th>Batch<th>Style<th>Step</thead><tbody>{body}</tbody></table>{guess}
<div class="noprint"><p><button data-print="1">Print</button> <button class="quiet" data-copy="txt">Copy as text</button></p>
<textarea id="txt" readonly rows="6" aria-label="Schedule as plain text">{e(S.plain_text(rows, c["bake_date"], STYLE_NAME))}</textarea>
<p><a href="/durations">Change durations</a> or <a href="/cycle/{c['id']}">change the plan</a></p></div>""")


def durations_page(app, con, args, form, err):
    saved, rows = stages(con), ""
    for k, (label, _, known) in S.STAGES.items():
        est = ("e_" + k in form) if form else saved[k]["is_estimate"]
        rows += (f'<div class="row"><label for="{k}">{e(label)}{"" if known else " <span class=dim>(placeholder)</span>"}</label>'
                 f'<input id="{k}" type="number" min="0" max="600" name="{k}" required value="{e(form.get(k, saved[k]["minutes"]))}">'
                 f'<label><input type="checkbox" name="e_{k}"{" checked" if est else ""}> Estimate</label></div>')
    end = S.finish(S.build(dict(enumerate(STYLE_NAME, 1)), {k: r["minutes"] for k, r in saved.items()}))
    return page("Durations", f"""<h1>Durations in minutes</h1>{flag(err)}
<p>With four batches from 18:00, the last dough is in the fridge at <strong>{S.clock(end)}</strong>.</p>
{flag("This finishes after 02:30.") if end > S.LATEST else ""}
<p class="dim">Clear Estimate once you have timed a step. Placeholders were not in the requirements.</p>
<form method="post">{rows}<div class="save"><button>Save and recalculate</button></div></form>""")


def durations_post(app, con, args, form):
    for k, (label, _, _) in S.STAGES.items():
        v, est = R.parse(k, form.get(k, ""), "int", 0, 600, label), "e_" + k in form
        if v is None:
            raise BookError(f"{label}: enter the minutes.")
        con.execute("UPDATE stage_duration SET minutes=?, is_estimate=?, updated_at=? "
                    "WHERE stage=? AND (minutes!=? OR is_estimate!=?)", (v, est, db.now().isoformat(), k, v, est))
    return "/durations"


# ---- R1 bake log ----

GROUPS = [("Loaves", ["loaves_good", "loaves_reject", "sold", "kept_home"]),
          ("Scores", ["crust_score", "crumb_score", "overall_score"]),
          ("Temperatures and bake", ["room_temp_c", "dough_temp_c", "oven_top_c", "oven_bottom_c",
                                     "bake_minutes", "loaf_weight_post_bake_g"]),
          ("Clock times", [f for f, v in R.FIELDS.items() if v[1] == "time"]),
          ("Notes", ["issues", "feedback"])]
SHARED = ["levain_refresh_at", "levain_stiff_at", "room_temp_c", "oven_top_c", "oven_bottom_c"]


def field_row(f, style, value, seen):
    kind, name, v = R.FIELDS[f][1], e(R.label(f, style)), e(value)
    hidden = f'<input type="hidden" name="o_{f}" value="{e(seen)}">'
    if kind == "score":
        radios = "".join(f'<label><input type="radio" name="{f}" value="{n}" aria-label="{name} {n}"'
                         f'{" checked" if value == str(n) else ""}><span>{n}</span></label>' for n in range(1, 6))
        return (f'<div class="row"><span>{name}</span>{hidden}<input type="radio" hidden name="{f}" value=""{"" if value else " checked"}>'
                f'<div class="scores">{radios}</div><button type="button" class="quiet" data-clear="{f}" aria-label="Clear {name}">Clear</button></div>')
    if kind == "text":
        return f'<p><label for="{f}">{name}</label>{hidden}<textarea id="{f}" name="{f}">\n{v}</textarea></p>'
    if kind == "time":
        return (f'<div class="row"><label for="{f}">{name}</label>{hidden}<input id="{f}" type="time" name="{f}" value="{v}">'
                f'<button type="button" class="quiet" data-now="{f}" aria-label="Set {name} to now">Now</button></div>')
    return (f'<div class="row"><label for="{f}">{name}</label>{hidden}<input id="{f}" type="text" '
            f'inputmode="{"decimal" if kind == "real" else "numeric"}" name="{f}" value="{v}"></div>')


def log_page(app, con, args, form, err):
    c, style = get_cycle(con, args[0]), args[1]
    need_style(style)
    cid, past, st = c["id"], R.is_past(c), R.load(con, c["id"], style)
    here = f"/cycle/{cid}/log/{style}"
    u = st["unaccounted"]
    if u is None:
        recon = '<p class="dim">Unaccounted: enter good loaves, sold and kept at home to see it.</p>'
    elif u:
        recon = flag(f"{u} unaccounted" if u > 0 else f"{-u} more sold or kept than baked")
    else:
        recon = "<p>Unaccounted: 0</p>"
    status = "<p>Complete record</p>" if st["status"] == "complete" else ""
    if st["status"] == "partial":
        status = (f'<p class="tag">Partial record, {len(st["missing"])} blank</p><details><summary>Still blank</summary>'
                  f'{e(", ".join(R.label(f, style) for f in st["missing"]))}</details>')
    fill = ""
    for s in STYLE_NAME:
        cur = R.load(con, cid, s)["current"]
        vals = {f: R.show(f, cur[f]) for f in SHARED if cur[f] is not None}
        if s != style and vals:
            fill = (f'<p><button type="button" class="quiet" data-fill="{e(json.dumps(vals))}">'
                    f'Copy oven, room and levain values from {e(STYLE_NAME[s])}</button></p>')
            break
    shown, editable, body = R.fields_for(style), False, ""
    for title, names in GROUPS:
        body += f"<h2>{title}</h2>"
        for f in (x for x in names if x in shown):
            cur, val = st["current"][f], R.show(f, st["current"][f])
            if past and cur is not None:
                was = (f'<small class="dim"> originally {e(R.show(f, st["original"][f]))}</small>'
                       if cur != st["original"][f] else "")
                body += (f'<div class="row"><span>{e(R.label(f, style))}</span><span class="text">{e(val)}{was}</span>'
                         f'<a href="{here}/correct/{f}">Correct</a></div>')
            else:
                editable = True
                body += field_row(f, style, form.get(f, val), form.get("o_" + f, val))
    notes = "".join(
        f'<p class="text"><strong>{e(R.label(n["field"], style))}</strong>: '
        f'{e(R.show(n["field"], R.typed(n["field"], n["old_value"])) or "blank")} → {e(R.show(n["field"], R.typed(n["field"], n["new_value"])))}. '
        f'{e(n["note"])} <span class="dim">{e(n["noted_at"][:16].replace("T", " "))}</span></p>' for n in st["notes"])
    plan = (st["record"]["loaves_planned"] if st["record"] else R.planned(con, cid, style)[1])
    return page(f"{STYLE_NAME[style]} log", f"""<h1>{e(STYLE_NAME[style])}</h1>
<p class="dim"><a href="/cycle/{cid}">{e(dates(c))}</a>, {f'{plan} loaves planned' if plan else 'not in the plan'}</p>{style_tabs(f"/cycle/{cid}/log", style)}
{flag(err)}{status}{recon}{'<p class="dim">Past bake: recorded values can only be corrected with a note.</p>' if past else ''}
<form method="post" data-log>{fill if editable else ''}{body}{'<div class="save"><button>Save log</button></div>' if editable else ''}</form>
{'<h2>Change history</h2>' + notes if notes else ''}<p><a href="/history/{style}">Compare the last three bakes</a></p>""")


def log_post(app, con, args, form):
    c = get_cycle(con, args[0])
    need_style(args[1])
    R.save(con, c, args[1], form)
    return f"/cycle/{c['id']}/log/{args[1]}"


def correct_page(app, con, args, form, err):
    c, style, f = get_cycle(con, args[0]), args[1], args[2]
    need_style(style)
    if f not in R.fields_for(style):
        raise NotFound
    cur = R.show(f, R.load(con, c["id"], style)["current"][f])
    kind, val = R.FIELDS[f][1], e(form.get("value", cur))
    box = (f'<textarea id="v" name="value" required>\n{val}</textarea>' if kind == "text" else
           f'<input id="v" name="value" required type="{"time" if kind == "time" else "text"}" value="{val}">')
    return page("Correct a value", f"""<h1>Correct: {e(R.label(f, style))}</h1>{flag(err)}
<p class="text">Recorded value: <strong>{e(cur)}</strong>. It stays visible in the change history.</p>
<form method="post"><p><label for="v">Corrected value</label><br>{box}</p>
<p><label for="n">Why it changed</label><textarea id="n" name="note" required>{e(form.get("note", ""))}</textarea></p>
<button>Add correction</button> <a href="/cycle/{c['id']}/log/{style}">Cancel</a></form>""")


def correct_post(app, con, args, form):
    c = get_cycle(con, args[0])
    need_style(args[1])
    if not R.is_past(c):
        raise BookError("This bake is not past yet. Change the value on the log itself.")
    R.correct(con, c, args[1], args[2], form.get("value", ""), form.get("note", ""))
    return f"/cycle/{c['id']}/log/{args[1]}"


def history_page(app, con, args, form, err):
    style = args[0]
    need_style(style)
    bakes, tabs = R.history(con, style), style_tabs("/history", style)
    if not bakes:
        return page("History", f"<h1>History</h1>{tabs}<p>No {e(STYLE_NAME[style])} bake has been logged yet.</p>")
    head = "".join(f'<th><a href="/cycle/{b["cycle"]["id"]}/log/{style}">{e(b["cycle"]["bake_date"])}</a>'
                   f'{"<br><span class=tag>Partial</span>" if b["status"] == "partial" else ""}' for b in bakes)
    lost = "".join("<td>–" if b["unaccounted"] is None else
                   f'<td{" class=tag" if b["unaccounted"] else ""}>{b["unaccounted"]}' for b in bakes)
    rows = ""
    for f in R.fields_for(style):
        rows += f"<tr><th scope=row>{e(R.label(f, style))}"
        for b in bakes:
            rows += f'<td class="text">{e(R.show(f, b["current"][f])) or "–"}'
            if b["delta"].get(f):
                rows += f'<small>{e(b["delta"][f])}</small>'
            if b["current"][f] != b["original"][f]:
                rows += f'<small>was {e(R.show(f, b["original"][f]))}</small>'
    return page("History", f"""<h1>History</h1>{tabs}<p class="dim">Newest first. The smaller figure is the change from the bake before it.</p>
<div class="scroll"><table><thead><tr><th>{head}</thead><tbody><tr><th scope=row>Unaccounted{lost}{rows}</tbody></table></div>""")


# ---- R9 backup ----

def count_table(columns):
    out = "<table><thead><tr><th>" + "".join(f"<th>{e(h)}" for h, _ in columns) + "</thead><tbody>"
    for k in columns[0][1]:
        if any(c[k] is not None for _, c in columns):
            out += f"<tr><th scope=row>{k.capitalize()}" + "".join(f"<td>{'–' if c[k] is None else c[k]}" for _, c in columns)
    return out + "</tbody></table>"


def backup_page(app, con, args, form, err):
    files = app.backups.daily() + sorted(app.backups.dir.glob("before-*.db"), reverse=True)
    rows = "".join(f'<div class="row"><span>{e(p.name)}</span><a href="/backup/restore/{quote(p.name)}">Restore…</a></div>' for p in files)
    return page("Backup", f"""<h1>Backup</h1>{flag(err)}
<p>A copy is written after midnight for each day you use the app, and when you stop it. The last {KEEP} days are kept.</p>
<form method="post"><button>Back up now</button></form><h2>Copies</h2>{rows or '<p>No copies yet.</p>'}
<p class="dim text">Stored in {e(app.backups.dir)}. They are on the same disk as the book, so copy the folder elsewhere from time to time.</p>""")


def backup_post(app, con, args, form):
    app.backups.write(db.now().date())
    return "/backup"


def restore_page(app, con, args, form, err):
    p = app.backups.find(args[0])
    db.check_book(p)
    return page("Restore", f"""<h1>Replace the whole book?</h1>{flag(err)}
<p class="flag">Restoring {e(p.name)} replaces everything in the current book. The two are not merged, so anything entered since that copy will be gone from the book.</p>
{count_table([("Current book", db.counts(app.book)), ("This copy", db.counts(p))])}
<p>The current book is saved as a “before-restore” copy first.</p>
<form method="post"><p><label><input type="checkbox" name="sure" value="yes" required> Replace the current book with this copy</label></p>
<button>Replace book</button> <a href="/backup">Cancel</a></form>""")


def restore_post(app, con, args, form):
    if form.get("sure") != "yes":
        raise BookError("Tick the box to confirm the replacement.")
    con.close()  # Windows cannot replace a file that is open
    app.backups.restore(args[0])
    return "/backup/done"


def restored_page(app, con, args, form, err):
    return page("Book replaced", "<h1>Book replaced</h1><p>These are the counts in the book now.</p>"
                + count_table([("Current book", db.counts(app.book))]) + '<p><a class="button" href="/">Open the cycles</a></p>')
