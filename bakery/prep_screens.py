"""Screens for the preparation sheet and the recipes."""
import json
from urllib.parse import urlencode

from . import db, prep as P, quality as Q, records as R, schedule as S
from .db import BookError, STYLE_NAME
from .screens import ADD, NotFound, crumbs_for, dates, e, flag, get_cycle, need_style, page, saved_form, style_tabs


def task_row(x, past):
    box = (f'<input type="checkbox" data-save="done" aria-label="{e(x["text"])}: done"'
           f'{" checked" if x["done"] else ""}{" disabled" if past else ""}>')
    when = f'<td class="num">{e(x["when"])}' if x["when"] else ""
    live = ' data-live="1"' if x.get("live") else ""
    return (f'<tr id="t-{x["key"]}" data-task="{x["key"]}"{live}{" class=done" if x["done"] else ""}>'
            f'<td colspan="{2 if x["when"] else 3}">{e(x["text"])}{when}<td class="tick"><label>{box}</label></tr>')


def step_row(x, past):
    name, small = e(x["name"]), ""
    if x["late"] and not past or x["late"] and x["done"]:
        small = f'<small>Plan {x["plan"]}, {"+" if x["late"] > 0 else "−"}{abs(x["late"])} min</small>'
    elif not x["done"] and not x["due"]:
        small = "<small>Not recorded</small>"
    if "note" in x:
        small = f'<small>{e(x["note"])}</small>' if x["note"] else ""
    at = x["at"] or "–" if past else (
        f'<input type="text" inputmode="numeric" autocomplete="off" data-save="actual" '
        f'aria-label="{e(x["text"])}, time finished" value="{x["at"]}">')
    box = (f'<input type="checkbox" data-save="done" aria-label="{e(x["text"])}: done"'
           f'{" checked" if x["done"] else ""}{" disabled" if past else ""}>')
    return (f'<tr id="t-{x["key"]}" data-task="{x["key"]}" data-step="1"{" class=done" if x["done"] else ""}>'
            f'<td>{name}{small}<td class="num guide">{x["due"]}<td class="num">{at}<td class="tick"><label>{box}</label></tr>')


def badge(no):
    """Decoration beside a container's name; the number is always shown, so colour is never the only sign."""
    return f'<span class="badge" style="--c:var(--c{no})" aria-hidden="true">{no}</span>'


def finish_line(s):
    """When the night ends."""
    plan = "" if s["finish"] == s["planned"] else f' (plan {S.clock(s["planned"])})'
    warn = '<p class="flag">This finishes after 02:30.</p>' if s["finish"] > S.LATEST else ""
    return f'<div id="next"><p>Last dough in the fridge at <strong>{S.clock(s["finish"])}</strong>{plan}.</p>{warn}</div>'


def mins(n):
    return f"{n} min" if n < 60 else f"{n // 60} h" + (f" {n % 60} min" if n % 60 else "")


def job_card(x, steps_in, now, day):
    """The one job to do now. app.js keeps the times fresh while the page stays open."""
    start, end, wait, late = S.clock(x["start"]), S.clock(x["end"]), x["start"] - now, now - x["end"]
    if wait > 720:
        by = f'Starts {day:%a} {day.day} {day:%b} at <strong>{x["mark"]}{start}</strong>'
    elif wait > 0:
        by = f'Starts at <strong>{x["mark"]}{start}</strong>, in {mins(wait)}'
    else:
        by = f'Finish by <strong>{x["mark"]}{end}</strong>'
    return (f'<section class="hero" id="job" aria-label="Do now" data-key="{x["key"]}" data-name="{e(x["text"])}" data-short="{e(x["action"])}, container {x["batch"]}" '
            f'data-start="{x["start"]}" data-end="{x["end"]}" data-mark="{x["mark"]}">'
            f'<div class="top">{badge(x["batch"])}<span>Container {x["batch"]}, {e(STYLE_NAME[x["style"]])}</span>'
            f'<span class="of">Step {x["step"]} of {steps_in}</span></div>'
            f'<h2>{e(x["action"])}</h2><p class="by">{by}</p>'
            f'<p class="late"{" hidden" if late <= 0 else ""}>{mins(max(late, 0))} late</p>'
            f'<button type="button" class="go" data-finish="1" aria-label="{e(x["text"])}: done now">Done</button>'
            '<p class="oops" role="alert" hidden></p>'
            '<button type="button" class="alt" data-finish="other">Finished at another time</button></section>')


def night(rows, now):
    """Every container's steps on one line each. Filled = finished."""
    bars = []
    for x in rows:
        if x["done"]:
            bars.append((x["batch"], x["done_min"] - x["takes"], x["done_min"], " d"))
        elif x["start"] is not None:
            bars.append((x["batch"], x["start"], x["end"], ""))
    lo = min(b[1] for b in bars) // 60 * 60
    hi = max(-(-max(b[2] for b in bars) // 60) * 60, lo + 60)
    pos = lambda m: round((m - lo) * 100 / (hi - lo), 2)
    lanes = ""
    for no in sorted({x["batch"] for x in rows}):
        mine = "".join(f'<i class="bar{d}" style="left:{pos(a)}%;width:{max(1.6, round(pos(z) - pos(a), 2))}%"></i>'
                       for n, a, z, d in bars if n == no)
        lanes += f'<div class="lane" style="--c:var(--c{no})">{badge(no)}<div class="rail">{mine}<i class="nowline"></i></div></div>'
    every = max(1, -(-(hi - lo) // 60 // 5))
    hours = "".join(f'<span style="left:{pos(h)}%">{S.clock(h)[:2]}</span>' for h in range(lo, hi, every * 60))
    line = f"{pos(now)}%" if lo <= now <= hi else "-99px"
    done = sum(x["done"] for x in rows)
    return (f'<div id="night"><h3>The whole night</h3><div class="lanes" role="img" data-lo="{lo}" data-hi="{hi}" style="--now:{line}" '
            f'aria-label="Timeline: {done} of {len(rows)} steps finished.">'
            f'{lanes}<div class="hours">{hours}</div></div></div>')


def now_view(con, c, t):
    rows, s, day = t["after"], P.step_summary(con, c), P.day_date(c, "dough")
    now = int((db.now() - P._midnight(c)).total_seconds() // 60)
    todo = s["todo"]
    if todo:
        x = todo[0]
        card = job_card(x, sum(r["batch"] == x["batch"] for r in rows), now, day)
    else:
        card = (f'<section class="hero" id="job"><h2>All dough is in the fridge</h2>'
                f'<p class="by">Last one at <strong>{S.clock(s["finish"])}</strong></p></section>')
    off = s["finish"] - s["planned"]
    off = f'{mins(abs(off))} {"behind" if off > 0 else "ahead of"} plan' if off else "On plan"
    # While the job is late, show the night as if it finished now. Nothing is saved. app.js reads one
    # entry for each late minute (from data-from), so the time stays right while the page stays open.
    ifnow, end, late = [], s["finish"], False
    if todo:
        first, late = todo[0]["end"], now > todo[0]["end"]
        ifnow = P.finish_if_done(con, c, todo[0], range(max(first, now), max(first, now) + 241))
        end = ifnow[0] if late else end
    off = (f'<small id="off"{" hidden" if late else ""}>{off}</small>'
           f'<small id="ifnow"{"" if late else " hidden"}>If you finish this step now</small>')
    data = f' data-from="{max(first, now)}" data-plan="{s["finish"]}" data-ifnow="{" ".join(map(str, ifnow))}"' if todo else ""
    # app.js puts the Undo row into #below. It may offer only the last finished step of a container.
    last = {} if R.is_past(c) else {x["batch"]: x for x in sorted(rows, key=lambda x: x["step"]) if x["done"]}
    saved = P.saved_tasks(con, c)
    can = e(json.dumps({x["key"]: saved[x["key"]] for x in last.values()}))
    body = (f'{card}<div id="below" data-undo="{can}"></div><p class="finish"{data}><span>Last dough in the fridge{off}</span>'
            f'<strong>{S.clock(end)}</strong></p>'
            f'<p class="flag" id="too-late"{"" if end > S.LATEST else " hidden"}>This finishes after 02:30.</p>')
    skipped = sum(not r["done"] and r["start"] is None for r in rows)
    if skipped:
        body += (f'<p class="dim">{skipped} earlier {"step was" if skipped == 1 else "steps were"} not recorded. '
                 f'<a href="/cycle/{c["id"]}/prep/dough/steps">See All steps</a></p>')
    if todo[1:]:
        body += '<h3>After that</h3><ul class="list">' + "".join(
            f'<li><span class="t">{x["due"]}</span>{badge(x["batch"])}<span class="g">{e(x["action"])}'
            f'<small>Container {x["batch"]}, {e(STYLE_NAME[x["style"]])}</small></span></li>' for x in todo[1:4]) + "</ul>"
    if any(x["mark"] for x in todo[:4]):
        body += '<p class="dim">~ uses a placeholder time. <a href="/durations">Change step times</a></p>'
    base = int(P._midnight(c).timestamp() * 1000)
    side = '<table class="side"><tbody>' + "".join(task_row(x, False) for x in t["before"]) + "</tbody></table>"
    return (f'<div class="cols" data-base="{base}"><div id="now">{body}</div>'
            f'<div>{night(rows, now)}<h3>Alongside</h3>{side}</div></div>')


def dough_tabs(cid, view, w):
    rows = [r for g in w["groups"] for r in g["rows"]]
    weigh = f'Weigh {sum(r["done"] for r in rows)}/{len(rows)}'
    return '<div class="seg noprint" id="seg" role="navigation" aria-label="Dough day">' + "".join(
        f'<a href="/cycle/{cid}/prep/dough{path}"{" aria-current=page" if view == key else ""}>{label}</a>'
        for key, path, label in (("now", "", "Now"), ("weigh", "/weigh", weigh), ("steps", "/steps", "All steps"))) + "</div>"


def measures(con, c, key, fields, past):
    """Values written down beside the steps. key "all" fills every container at once."""
    states = [R.load(con, c, k) for k in ([key] if key != "all" else [f"b{b['batch_no']}" for b in R.batches(con, c["id"])])]
    rows = ""
    for f in fields:
        vals = {R.show(f, s["current"][f]) for s in states}
        v, mixed = (vals.pop(), "") if len(vals) == 1 else ("", "<small>Different in each container</small>")
        name = "Problems or notes" if f == "issues" else R.label(f, states[0]["style"])
        who = "" if key == "all" else f", container {key[1:]}"
        if past:
            cell = f'<span class="text">{e(v) or "–"}</span>'
        elif f == "issues":
            cell = f'<textarea rows="1" data-save="actual" aria-label="{name}{who}">\n{e(v)}</textarea>'
        else:
            cell = (f'<input type="text" inputmode="{"decimal" if R.FIELDS[f][1] == "real" else "numeric"}" autocomplete="off" '
                    f'data-save="actual" aria-label="{name}{who}" value="{e(v)}">')
        rows += f'<tr id="m-{key}-{f}" data-field="{f}" data-key="{key}"><td>{name}{mixed}<td>{cell}</tr>'
    return f'<table class="sheet measure"><tbody>{rows}</tbody></table>'


def bake_tables(con, c, rows, past):
    last = rows[-1]
    end = "" if past or not last["time"] else (
        f'Last load out of the oven {"at" if last["done"] else "at about"} <strong>{last["time"]:%H:%M}</strong>.')
    return (f'<div id="next">{f"<p>{end}</p>" if end else ""}</div>'
            + table("<th>Step<th class=num>When<th class=num>Done at<th class=tick>Done", "".join(step_row(x, past) for x in rows), " steps")
            + ('' if past else '<p class="dim noprint">Loads follow container order. ~ is an estimate. <a href="/durations">Change temperature, load size or times</a></p>')
            + "<section><h2>Oven, for all containers</h2>"
            + measures(con, c, "all", ("oven_top_c", "oven_bottom_c", "bake_minutes"), past) + "</section>")


def day_tabs(con, c, day):
    tabs = ""
    for d, (done, total) in P.progress(P.weights(con, c), P.tasks(con, c)).items():
        when = P.day_date(c, d)
        count = f"{done}/{total} done" if total else "No record"
        tabs += (f'<a href="/cycle/{c["id"]}/prep/{d}"{" aria-current=page" if d == day else ""}>'
                 f'<strong>{P.DAYS[d][0]}</strong><span class="when"><br>{when:%a} {when.day} {when:%b}</span><br><small>{count}</small></a>')
    return f'<div class="tabs days" id="days">{tabs}</div>'


def step_tables(con, c, rows, past):
    body = '<h2 id="steps">Steps</h2>'
    if not past:
        body += ('<p class="dim noprint">Tick a step when it is finished, and that container\'s next times are worked out again. '
                 'Ticked late? Type the real time under Finished.</p>' + finish_line(P.step_summary(con, c)))
    for no in sorted({x["batch"] for x in rows}):
        mine = sorted((x for x in rows if x["batch"] == no), key=lambda x: x["step"])
        body += (f'<section><h3>{badge(no)}Container {no}: {e(STYLE_NAME[mine[0]["style"]])}</h3>'
                 + table("<th>Step<th class=num>Start<th class=num>Finished<th class=tick>Done",
                         "".join(step_row(x, past) for x in mine), " steps")
                 + measures(con, c, f"b{no}", ("dough_temp_c", "room_temp_c", "issues"), past) + "</section>")
    if not past and any(x["due"].startswith("~") for x in rows):
        body += '<p class="dim">~ uses a placeholder time. <a class="noprint" href="/durations">Change step times</a></p>'
    return body


def weight_row(r, g, past):
    name = e(r["name"])
    where = f'container {g["batch"]}' if g["batch"] else "stiff starter"
    guide = f'{P.show(r["guide"])} g' if r["guide"] is not None else (
        "–" if past else f'<a href="/recipes/{g["style"]}">Not set</a>')
    note = ""
    if r["moved"]:
        old = f'{P.show(r["old_guide"])} g' if r["old_guide"] is not None else "not set"
        note = f'<small class="tag">Weighed when the guide was {old}. Check it, then tick again.</small>'
    elif r["actual"] is not None and r["guide"] is not None and r["actual"] != r["guide"]:
        diff = round(r["actual"] - r["guide"], 1)
        note = f'<small>{"+" if diff > 0 else "−"}{P.show(abs(diff))} g from guide</small>'
    if past:
        actual = f'{P.show(r["actual"])} g' if r["actual"] is not None else "–"
    else:
        actual = (f'<input type="text" inputmode="decimal" autocomplete="off" data-save="actual" '
                  f'aria-label="{name}, actual grams, {where}" value="{P.show(r["actual"])}">')
    box = (f'<input type="checkbox" data-save="done" aria-label="{name}, {where}: done"'
           f'{" checked" if r["done"] else ""}{" disabled" if past else ""}>')
    return (f'<tr id="w-{g["batch"]}-{r["item"]}" data-batch="{g["batch"]}" data-item="{r["item"]}"'
            f'{" class=done" if r["done"] else ""}><td>{name}{note}<td class="num guide">{guide}'
            f'<td class="num">{actual}<td class="tick"><label>{box}</label></tr>')


def table(head, rows, kind=""):
    return f'<table class="sheet{kind}"><thead><tr>{head}</thead><tbody>{rows}</tbody></table>' if rows else ""


def prep_page(app, con, args, form, err):
    c = get_cycle(con, args[0])
    cid, past = c["id"], R.is_past(c)
    day = args[1] if len(args) > 1 else P.today_tab(c)
    if day not in P.DAYS:
        raise NotFound
    view = ("print" if past else args[2] if len(args) > 2 else "now") if day == "dough" else ""  # print = all of it
    if not R.batches(con, cid):
        return page("Preparation sheet", '<h1>Preparation sheet</h1><p>Nothing is planned yet. '
                    f'<a href="/cycle/{cid}">Enter the loaves for each container</a> first.</p>', crumbs_for(c, "Preparation sheet"))
    w, t = P.weights(con, c), P.tasks(con, c)
    task_head = "<th colspan=2>What to do<th class='num when'>Time<th class=tick>Done"
    body = now_view(con, c, t[day]) if view == "now" else ""
    if view in ("", "print"):
        body += table(task_head, "".join(task_row(x, past) for x in t[day]["before"]))
    for g in w[day]["groups"] if view in ("", "weigh", "print") else []:
        body += f'<section><h2>{badge(g["batch"]) if day == "dough" and g["batch"] else ""}{e(g["title"])}</h2>'
        if g["note"]:
            body += f'<p class="dim">{e(g["note"])} <a class="noprint" href="/recipes/starter">Change</a></p>'
        body += table("<th>Weigh<th class=num>Guide<th class=num>Actual, g<th class=tick>Done",
                      "".join(weight_row(r, g, past) for r in g["rows"])) + "</section>"
    if view in ("steps", "print"):
        body += step_tables(con, c, t[day]["after"], past)
    elif day == "bake":
        body += bake_tables(con, c, t[day]["after"], past)
    elif day == "prep" and t[day]["after"]:
        body += "<h2>Then</h2>" + table(task_head, "".join(task_row(x, past) for x in t[day]["after"]))
    left = "".join(f'<li>Container {r["batch_no"]}, {e(STYLE_NAME[r["style"]])}: {e(r["ingredient"])}, {P.show(r["actual_g"])} g</li>'
                   for r in w[day]["left"])
    if left and view not in ("now", "steps"):
        body += f'<h2>Weighed, but no longer in the plan</h2><ul>{left}</ul>'
    if past:
        help_ = '<p class="dim">This bake is past, so the sheet is read-only. It shows only the weights that were recorded.</p>'
    elif view in ("now", "steps"):
        help_ = ""
    elif w[day]["groups"]:
        help_ = '<p class="dim noprint">Tick a row if you used the guide weight. If not, type what you used. Each change saves by itself.</p>'
    else:
        help_ = '<p class="dim noprint">Tick each step as you finish it. The next times are worked out from it, and each change saves by itself.</p>'
    unset = sum(r["guide"] is None for g in w[day]["groups"] for r in g["rows"])
    warn = ""
    if unset and not past and view not in ("now", "steps"):
        warn = (f'<p class="flag noprint">{unset} {"ingredient has" if unset == 1 else "ingredients have"} no guide weight yet. '
                'Tap “Not set” to add it to the recipe.</p>')
    links = {"dough": f'<a href="/cycle/{cid}/schedule">Original Friday plan</a>'}.get(day, "")
    here = f"/cycle/{cid}/prep/{day}"
    if view == "print" or not view:
        printer = '<button data-print="1">Print this day</button>'
    else:
        printer = f'<a class="button" href="{here}/print?go=1">Print this day</a>'
    tools = f"""<p>{printer} <button class="quiet" data-copy="txt">Copy as text</button></p>
<textarea id="txt" readonly rows="5" aria-label="This day as plain text">{e(P.plain_text(c, day, w, t))}</textarea>
<p class="links">{links} <a href="/recipes/country">Change recipes</a> <a href="/cycle/{cid}">Change the plan</a></p>"""
    if view == "now":
        tools = f"<details><summary>Print, copy or change the plan</summary>{tools}</details>"
    tabs = Q.sub_tabs(con, cid, "bake") if day == "bake" else dough_tabs(cid, view, w[day]) if day == "dough" and not past else ""
    url = here + (f"/{view}" if view in ("weigh", "steps", "print") and not past else "")
    sat = P.day_date(c, "bake")
    title, crumbs = f'<h1>Preparation for {e(dates(c).split(" to ")[1])}</h1>', crumbs_for(c, "Preparation sheet")
    if view == "now":  # a short header, so that Done is on the first screen of a small phone
        title = f'<div class="brief"><h1>{sat:%a} {sat.day} {sat:%b}</h1><a class="button quiet" href="/cycle/{cid}">Open bake</a></div>'
        crumbs = ()
    return page("Preparation sheet", f"""{title}{flag(err)}
{day_tabs(con, c, day)}{tabs}{help_}{warn}
<div id="sheet" data-url="{url}">{body or "<p>Nothing was recorded for this day.</p>"}</div>
<div class="noprint">{tools}</div>""", crumbs)


def prep_post(app, con, args, form):
    c = get_cycle(con, args[0])
    if args[1] not in P.DAYS:
        raise NotFound
    tick = form.get("done") == "1"
    url = f"/cycle/{c['id']}/prep/{args[1]}"
    view = args[2] if len(args) > 2 else ""
    if form.get("now") == "1":  # from the Now tab; the answer carries what Undo needs
        key = form.get("task", "")
        before = P.saved_tasks(con, c).get(key)
        if form.get("what") == "undo":
            P.undo_step(con, c, key, form.get("actual", ""))
            return url
        if before and form.get("what") == "actual":
            raise BookError(f"This step was already finished at {before[11:16]}. To correct it, use All steps.")
        if form.get("what") == "actual" and not form.get("actual", "").strip():
            raise BookError("Type a time such as 1905.")
        P.set_step(con, c, key, form.get("what"), form.get("actual", ""), True)
        return url if before else f"{url}?{urlencode({'set': P.saved_tasks(con, c)[key]})}"
    if args[1] == "dough" and not view:  # answer with the tab that shows the row
        view = "weigh" if "item" in form else "steps" if "field" in form or "-step" in form.get("task", "") else ""
    if "field" in form:
        key = form.get("key", "")
        for k in [f"b{b['batch_no']}" for b in R.batches(con, c["id"])] if key == "all" else [key]:
            R.set_one(con, c, k, form["field"], form.get("actual", ""))
    elif "task" in form:
        if "-step" in form["task"]:
            P.set_step(con, c, form["task"], form.get("what"), form.get("actual", ""), tick)
        elif form["task"].startswith("bake"):
            P.set_bake_step(con, c, form["task"], form.get("what"), form.get("actual", ""), tick)
        else:
            P.set_task(con, c, form["task"], tick)
    else:
        try:
            batch, item = int(form.get("batch", "")), int(form.get("item", ""))
        except ValueError:
            raise NotFound from None
        P.set_weight(con, c, batch, item, form.get("what"), form.get("actual", ""), tick)
    return url + (f"/{view}" if view else "")


# ---- recipes ----

NEW_ROWS = 2


def recipe_tabs(style):
    on = " aria-current=page" if style == "starter" else ""
    return style_tabs("/recipes", style).removesuffix("</div>") + f'<a href="/recipes/starter"{on}>Stiff starter</a></div>'


def starter_page(app, con, args, form, err):
    parts, extra = P.starter_recipe(con)
    rows = "".join(
        f'<div class="row"><label for="p{p["id"]}">{e(p["ingredient"])}</label><span><input type="text" inputmode="decimal" '
        f'id="p{p["id"]}" name="p_{p["id"]}" value="{e(form.get("p_%d" % p["id"], P.show(p["parts"])))}"> parts</span></div>'
        for p in parts)
    grams = P.starter_split(500, parts, extra)
    example = ", ".join(f'{P.show(grams[p["id"]])} g {e(p["ingredient"].lower())}' for p in parts)
    boxes = f"""<form method="post" data-log="1">{rows}
<div class="row"><label for="extra">Buffer: extra to make</label><span><input type="text" inputmode="decimal" id="extra" name="extra" value="{e(form.get("extra", P.show(extra) or "0"))}"> %</span></div>
<p>With the saved recipe, doughs that need 500 g take <strong>{example}</strong>: {P.show(sum(grams.values()))} g in total.</p>
<p class="dim">Each weight is rounded up to a whole gram. The starter per loaf is set in each bread's recipe. Anything already weighed is kept and marked for you to check.</p>
<div class="save"><button>Save recipe</button></div></form>"""
    return page("Recipes", at="/recipes/country", body=f"""<h1>Recipes: stiff starter</h1>{recipe_tabs("starter")}{flag(err)}
<p>The Dough day adds up the stiff starter for all containers, adds the buffer, and splits it by these parts.</p>
{saved_form(app, boxes, True, form)}""")


def starter_post(app, con, args, form):
    P.save_starter(con, form.get("extra", ""), {n: form.get(f"p_{n}", "") for n in (1, 2, 3)})
    return "/recipes/starter"


def recipe_row(key, name, grams, day, removable, removed):
    opts = "".join(f'<option value="{d}"{" selected" if d == day else ""}>{label} day</option>'
                   for d, (label, _) in P.DAYS.items())
    who = e(name) or "New ingredient"
    gone = (f'<label><input type="checkbox" name="x_{key}"{" checked" if removed else ""}> Remove</label>' if removable else "")
    gone = ADD.format(gone)
    return (f'<div class="row recipe"><input type="text" name="i_{key}" aria-label="Ingredient" placeholder="Add an ingredient" value="{e(name)}">'
            f'<span><input type="text" inputmode="decimal" name="g_{key}" aria-label="{who}, grams per loaf" placeholder="Not set" value="{e(grams)}"> g</span>'
            f'<select name="d_{key}" aria-label="{who}, day">{opts}</select>{gone}</div>')


def recipe_page(app, con, args, form, err):
    style = args[0]
    need_style(style)
    items, rows = P.recipe(con, style), ""
    for it in items:
        k = str(it["id"])
        rows += recipe_row(k, form.get(f"i_{k}", it["ingredient"]), form.get(f"g_{k}", P.show(it["grams_per_loaf"])),
                           form.get(f"d_{k}", it["day"]), True, f"x_{k}" in form)
    for n in range(NEW_ROWS):
        k = f"new{n}"
        rows += ADD.format(recipe_row(k, form.get(f"i_{k}", ""), form.get(f"g_{k}", ""), form.get(f"d_{k}", "prep"), False, False))
    total = sum(i["grams_per_loaf"] or 0 for i in items)
    unset = sum(i["grams_per_loaf"] is None for i in items)
    missing = f", not counting {unset} without a weight" if unset else ""
    boxes = f"""<form method="post" data-log="1">{rows}<div class="save"><button>Save recipe</button></div></form>"""
    return page("Recipes", at="/recipes/country", body=f"""<h1>Recipes: guide weight for one loaf</h1>{recipe_tabs(style)}{flag(err)}
<p>The preparation sheet multiplies these by the loaves in each container. One {e(STYLE_NAME[style])} adds up to <strong>{P.show(round(total, 1))} g</strong>{missing}.</p>
<p class="dim">Changes apply to every bake that is not past. Anything already weighed is kept and marked for you to check.</p>
{saved_form(app, boxes, items, form)}""")


def recipe_post(app, con, args, form):
    style = args[0]
    need_style(style)
    rows = []
    for k in (f[2:] for f in form if f.startswith("i_")):
        if not k.isdigit() and not k.startswith("new"):
            raise NotFound
        rows.append((int(k) if k.isdigit() else None, form[f"i_{k}"], form.get(f"g_{k}", ""),
                     form.get(f"d_{k}", ""), f"x_{k}" in form))
    P.save_recipe(con, style, rows)
    return f"/recipes/{style}"
