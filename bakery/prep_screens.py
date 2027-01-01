"""Screens for the preparation sheet and the recipes."""
from . import prep as P, quality as Q, records as R, schedule as S
from .db import STYLE_NAME
from .screens import NotFound, crumbs_for, dates, e, flag, get_cycle, need_style, page, style_tabs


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


def next_up(s):
    """Across all containers: what to do next, and when the night ends."""
    rows = "".join(f'<tr><td class="num guide">{x["due"]}<td>Container {x["batch"]}, {e(STYLE_NAME[x["style"]])}<br>{e(x["name"])}'
                   f'<td><button type="button" data-tick="t-{x["key"]}" aria-label="{e(x["text"])}: done now">Done</button></tr>'
                   for x in s["next"])
    plan = "" if s["finish"] == s["planned"] else f' (plan {S.clock(s["planned"])})'
    if rows:
        rows = f'<h3 class="noprint">Next up</h3><table class="next noprint"><tbody>{rows}</tbody></table>'
    warn = flag("This finishes after 02:30.") if s["finish"] > S.LATEST else ""
    return (f'<div id="next">{rows}<p>Last dough in the fridge at <strong>{S.clock(s["finish"])}</strong>{plan}.</p>{warn}</div>')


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
                 f'<strong>{P.DAYS[d][0]}</strong><br>{when:%a} {when.day} {when:%b}<br><small>{count}</small></a>')
    return f'<div class="tabs days" id="days">{tabs}</div>'


def step_tables(con, c, rows, past):
    body = '<h2 id="steps">Steps</h2>'
    if not past:
        body += ('<p class="dim noprint">Press Done when a step is finished, and that container\'s next times are worked out again. '
                 'Ticked late? Type the real time under Finished.</p>' + next_up(P.step_summary(con, c)))
    for no in sorted({x["batch"] for x in rows}):
        mine = sorted((x for x in rows if x["batch"] == no), key=lambda x: x["step"])
        body += (f'<section><h3>Container {no}: {e(STYLE_NAME[mine[0]["style"]])}</h3>'
                 + table("<th>Step<th class=num>Start<th class=num>Finished<th class=tick>Done",
                         "".join(step_row(x, past) for x in mine), " steps")
                 + measures(con, c, f"b{no}", ("dough_temp_c", "room_temp_c", "issues"), past) + "</section>")
    if not past and any(x["due"].startswith("~") for x in rows):
        body += '<p class="dim">~ uses a placeholder duration. <a class="noprint" href="/durations">Change durations</a></p>'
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
    if not R.batches(con, cid):
        return page("Preparation sheet", '<h1>Preparation sheet</h1><p>Nothing is planned yet. '
                    f'<a href="/cycle/{cid}">Enter the loaves for each container</a> first.</p>', crumbs_for(c, "Preparation sheet"))
    w, t = P.weights(con, c), P.tasks(con, c)
    task_head = "<th colspan=2>What to do<th class='num when'>Time<th class=tick>Done"
    body = table(task_head, "".join(task_row(x, past) for x in t[day]["before"]))
    for g in w[day]["groups"]:
        body += f'<section><h2>{e(g["title"])}</h2>'
        if g["note"]:
            body += f'<p class="dim">{e(g["note"])} <a class="noprint" href="/recipes/starter">Change</a></p>'
        body += table("<th>Weigh<th class=num>Guide<th class=num>Actual, g<th class=tick>Done",
                      "".join(weight_row(r, g, past) for r in g["rows"])) + "</section>"
    if day == "dough":
        body += step_tables(con, c, t[day]["after"], past)
    elif day == "bake":
        body += bake_tables(con, c, t[day]["after"], past)
    elif t[day]["after"]:
        body += "<h2>Then</h2>" + table(task_head, "".join(task_row(x, past) for x in t[day]["after"]))
    left = "".join(f'<li>Container {r["batch_no"]}, {e(STYLE_NAME[r["style"]])}: {e(r["ingredient"])}, {P.show(r["actual_g"])} g</li>'
                   for r in w[day]["left"])
    if left:
        body += f'<h2>Weighed, but no longer in the plan</h2><ul>{left}</ul>'
    if past:
        help_ = '<p class="dim">This bake is past, so the sheet is read-only. It shows only the weights that were recorded.</p>'
    elif w[day]["groups"]:
        help_ = '<p class="noprint"><a class="button quiet" href="#steps">Go to the steps</a></p>' if day == "dough" else ""
        help_ += '<p class="dim noprint">Tick a row if you used the guide weight. If not, type what you used. Each change saves by itself.</p>'
    else:
        help_ = '<p class="dim noprint">Tick each step as you finish it. The next times are worked out from it, and each change saves by itself.</p>'
    unset = sum(r["guide"] is None for g in w[day]["groups"] for r in g["rows"])
    warn = ""
    if unset and not past:
        warn = (f'<p class="flag noprint">{unset} {"ingredient has" if unset == 1 else "ingredients have"} no guide weight yet. '
                'Tap “Not set” to add it to the recipe.</p>')
    links = {"dough": f'<a href="/cycle/{cid}/schedule">Original Friday plan</a>'}.get(day, "")
    return page("Preparation sheet", f"""<h1>Preparation for {e(dates(c).split(" to ")[1])}</h1>{flag(err)}
{day_tabs(con, c, day)}{Q.sub_tabs(con, cid, "bake") if day == "bake" else ""}{help_}{warn}
<div id="sheet" data-url="/cycle/{cid}/prep/{day}">{body or "<p>Nothing was recorded for this day.</p>"}</div>
<div class="noprint"><p><button data-print="1">Print this day</button> <button class="quiet" data-copy="txt">Copy as text</button></p>
<textarea id="txt" readonly rows="5" aria-label="This day as plain text">{e(P.plain_text(c, day, w, t))}</textarea>
<p class="links">{links} <a href="/recipes/country">Change recipes</a> <a href="/cycle/{cid}">Change the plan</a></p></div>""", crumbs_for(c, "Preparation sheet"))


def prep_post(app, con, args, form):
    c = get_cycle(con, args[0])
    if args[1] not in P.DAYS:
        raise NotFound
    tick = form.get("done") == "1"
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
    return f"/cycle/{c['id']}/prep/{args[1]}"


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
    return page("Recipes", f"""<h1>Recipes: stiff starter</h1>{recipe_tabs("starter")}{flag(err)}
<p>The Dough day adds up the stiff starter for all containers, adds the buffer, and splits it by these parts.</p>
<form method="post" data-log="1">{rows}
<div class="row"><label for="extra">Buffer: extra to make</label><span><input type="text" inputmode="decimal" id="extra" name="extra" value="{e(form.get("extra", P.show(extra) or "0"))}"> %</span></div>
<p>With the saved recipe, doughs that need 500 g take <strong>{example}</strong>: {P.show(sum(grams.values()))} g in total.</p>
<p class="dim">Each weight is rounded up to a whole gram. The starter per loaf is set in each bread's recipe. Anything already weighed is kept and marked for you to check.</p>
<div class="save"><button>Save recipe</button></div></form>""")


def starter_post(app, con, args, form):
    P.save_starter(con, form.get("extra", ""), {n: form.get(f"p_{n}", "") for n in (1, 2, 3)})
    return "/recipes/starter"


def recipe_row(key, name, grams, day, removable, removed):
    opts = "".join(f'<option value="{d}"{" selected" if d == day else ""}>{label} day</option>'
                   for d, (label, _) in P.DAYS.items())
    who = e(name) or "New ingredient"
    gone = (f'<label><input type="checkbox" name="x_{key}"{" checked" if removed else ""}> Remove</label>' if removable else "")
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
        rows += recipe_row(k, form.get(f"i_{k}", ""), form.get(f"g_{k}", ""), form.get(f"d_{k}", "prep"), False, False)
    total = sum(i["grams_per_loaf"] or 0 for i in items)
    unset = sum(i["grams_per_loaf"] is None for i in items)
    missing = f", not counting {unset} without a weight" if unset else ""
    return page("Recipes", f"""<h1>Recipes: guide weight for one loaf</h1>{recipe_tabs(style)}{flag(err)}
<p>The preparation sheet multiplies these by the loaves in each container. One {e(STYLE_NAME[style])} adds up to <strong>{P.show(round(total, 1))} g</strong>{missing}.</p>
<p class="dim">Changes apply to every cycle that is not past. Anything already weighed is kept and marked for you to check.</p>
<form method="post" data-log="1">{rows}<div class="save"><button>Save recipe</button></div></form>""")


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
