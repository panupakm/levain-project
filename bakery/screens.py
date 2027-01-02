"""HTML screens. GET handlers take (app, con, args, form, error) and return HTML;
POST handlers take (app, con, args, form) and return the address to go to next."""
import json
import re
from datetime import date, timedelta
from html import escape
from urllib.parse import quote

from . import __version__, db, orders as O, records as R, schedule as S, status as T
from .backup import KEEP
from .db import BookError, STYLE_NAME


class NotFound(Exception):
    pass


class NotAllowed(Exception):
    """Something only the computer running the app may do, or a phone may not see."""


# What the menu and the Orders tabs say about Facebook; web.py sets it for each request.
FB = {"news": 0, "tab": False, "note": "", "server": False}


def e(v):
    return escape(str(v), quote=True)


def crumbs_for(cyc, *rest):
    """Bakes > this bake > rest. rest: a label, or a label followed by its address inside the bake."""
    here = f"/cycle/{cyc['id']}"
    out, rest = [("Bakes", "/"), (dates(cyc), here)], list(rest)
    while len(rest) > 1:
        out.append((rest.pop(0), f"{here}/{rest.pop(0)}"))
    return out + [(x, None) for x in rest]


def trail(crumbs):
    if not crumbs:
        return ""
    items = "".join(f'<li><a href="{href}">{e(label)}</a>' if href else f'<li aria-current="page">{e(label)}' for label, href in crumbs)
    return f'<div class="noprint" role="navigation" aria-label="Breadcrumb"><ol class="crumbs">{items}</ol></div>'


# The main menu. To swap History and Recipes, move their lines between the two lists.
# address, label, what it holds (shown on More), icon. In the open section, class f is filled and class cut is drawn on top of it.
MENU = [
    ("/", "Bakes", "Every bake and its plan", '<path class="f" d="M4 11a8 6 0 0 1 16 0v7a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1z"/><path class="cut" d="M9 9l2 3M13 8l2 3"/>'),
    ("/orders", "Orders", "Orders and customers", '<path class="f" d="M6 8h12l1 12H5z"/><path d="M9 8a3 3 0 0 1 6 0"/>'),
    ("/history/country", "History", "The last three bakes side by side", '<path d="M5 20V11M12 20V4M19 20v-6"/>'),
]
MORE = [
    ("/recipes/country", "Recipes", "Grams per loaf, and the stiff starter", '<path class="f" d="M6 4h12v16H6z"/><path class="cut" d="M9 9h6M9 13h6"/>'),
    ("/durations", "Step times", "Minutes per step, oven load and temperature", '<circle class="f" cx="12" cy="12" r="8"/><path class="cut" d="M12 8v4l3 2"/>'),
    ("/prices", "Prices and fees", "Loaf prices and delivery", '<path class="f" d="M4 12V4h8l8 8-8 8z"/><path class="cut" d="M8 8h.01"/>'),
    ("/facebook", "Facebook Page", "Get orders from your Page's messages", '<path class="f" d="M4 5h16v11h-9l-4 4v-4H4z"/><path class="cut" d="M8 9h8M8 12h5"/>'),
    ("/phone", "Phone", "Use Levain on your phone", '<path class="f" d="M7 3h10v18H7z"/><path class="cut" d="M11 18h2"/>'),
    ("/backup", "Backup", "Save or restore the book", '<path d="M12 4v10M8 10l4 4 4-4M5 19h14"/>'),
]


def more():
    """A private server has no page about phones: nothing there is "this computer"."""
    return [m for m in MORE if m[0] != "/phone" or not FB["server"]]


def menu(at):
    """at: the address of the open section. Phones show MENU and More; wide screens list MORE directly."""
    at = {"/customers": "/orders"}.get(at, at)

    def item(href, label, icon, here, kind=""):
        return (f'<a href="{href}"{kind}{" aria-current=page" if here else ""}>'
                f'<svg viewBox="0 0 24 24" aria-hidden="true">{icon}</svg><span>{label}</span>{news if href == "/orders" and not here else ""}</a>')

    n = FB["news"]
    news = f'<span class="count" aria-hidden="true">{n}</span><span class="sr">, {n} new {"chat" if n == 1 else "chats"}</span>' if n else ""

    under = at == "/more" or at in [m[0] for m in MORE]
    return ('<nav class="nav" aria-label="Main">' + "".join(item(h, t, i, h == at) for h, t, _, i in MENU)
            + item("/more", "More", '<path d="M4 7h16M4 12h16M4 17h16"/>', under, ' class="slim"') + "<hr>"
            + "".join(item(h, t, i, h == at, ' class="wide"') for h, t, _, i in more()) + "</nav>")


def more_page(app, con, args, form, err):
    from . import phone_screens as P
    rows = "".join(f'<li><a href="{h}"><span class="g">{t}<small>{e(FB["note"]) if h == "/facebook" and FB["note"] else what}</small></span><span aria-hidden="true">›</span></a></li>' for h, t, what, _ in more())
    return page("More", f'<h1>More</h1>{P.lock_bar(app)}<ul class="list links">{rows}</ul>', at="/more")


def page(title, body, crumbs=(), at=None):
    """at: the menu section. A page with a trail belongs to the section its trail starts with."""
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><title>{e(title)}</title>
<link rel="stylesheet" href="/style.css"><script src="/app.js" defer></script>
{menu(at or (crumbs[0][1] if crumbs else "/"))}
<main>{trail(crumbs)}{body}</main></html>"""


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


# ---- saved data is read-only until Edit is pressed ----

ADD = "<!--add-->{}<!--/add-->"  # parts of a form that only make sense while editing


def saved_form(app, html, saved, form):
    """html: one <form>. With something saved in it, it opens read-only; Edit opens it for changes.

    form: what was typed, after an error. Then it stays open, so nothing typed is lost."""
    if not saved:
        return html
    if app.edit or form:
        end = html.rindex("</button>") + len("</button>")
        return html[:end] + ' <a class="button quiet" href="?">Cancel</a>' + html[end:]
    bar = ' class="save"' if 'class="save"' in html else ""  # Edit sits where Save does
    html = re.sub(r'<(p|div) class="save">.*?</\1>', "", html, flags=re.S)
    html = re.sub(r"<!--add-->.*?<!--/add-->", "", html, flags=re.S)
    html = re.sub(r"<button.*?</button>", "", html, flags=re.S)
    html = re.sub(r'(<input(?![^>]*type="(?:hidden|radio|checkbox)")[^>]*?)(?: placeholder="[^"]*")?([^>]*? value="")', r'\1 placeholder="–"\2', html)
    html = re.sub(r"<textarea([^>]*)>\n</textarea>", r'<textarea\1 placeholder="–"></textarea>', html)
    body = html[html.index(">") + 1:html.rindex("</form>")]
    return f'<div class="ro"><fieldset disabled>{body}</fieldset><p{bar}><a class="button" href="?edit=1">Edit</a></p></div>'


# ---- cycles and plan ----

def status_tag(con, c):
    stage = T.now(con, c)[0]
    return f'<span class="stage {stage}">{T.NAMES[stage]}</span>'


def status_bar(con, c):
    """The six stages with the current one marked, and a way to move ahead by hand."""
    stage, auto = T.now(con, c)
    at = T.ORDER.index(stage)
    steps = "".join(f'<li{" aria-current=step" if i == at else " class=past" if i < at else ""}>{n}</li>' for i, n in enumerate(T.NAMES.values()))
    ahead = T.ORDER[T.ORDER.index(auto) + 1:]
    opts = f'<option value="">Automatic: {T.NAMES[auto]}</option>' + "".join(
        f'<option value="{k}"{" selected" if k == stage else ""}>{T.NAMES[k]}</option>' for k in ahead)
    move = (f'<details class="noprint"><summary>{"Set by hand. Change it" if stage != auto else "Change status"}</summary>'
            f'<form method="post" action="/cycle/{c["id"]}/status"><div class="row"><label for="stage">Status</label><select id="stage" name="stage">{opts}</select>'
            '<button>Save status</button></div><p class="dim">The status follows what you tick on the preparation sheet '
            'and the packing and delivery sheet. Choose a later one here if you did not tick everything.</p></form></details>') if ahead else ""
    return f'<ol class="stages" aria-label="Status">{steps}</ol>{move}'


def status_post(app, con, args, form):
    c = get_cycle(con, args[0])
    T.set_by_hand(con, c, form.get("stage", ""))
    return f"/cycle/{c['id']}"


def home(app, con, args, form, err):
    from . import phone_screens as P
    rows = ""
    for c in con.execute("SELECT * FROM bake_cycle ORDER BY bake_date DESC").fetchall():
        loaves = sum(b["loaves"] for b in R.batches(con, c["id"]))
        checked = con.execute("SELECT COUNT(*) FROM quality_check WHERE bake_cycle_id=?", (c["id"],)).fetchone()[0]
        rows += (f'<div class="row"><a href="/cycle/{c["id"]}">{e(dates(c))}</a>'
                 f'<span class="dim">{f"{loaves} loaves" if loaves else "No plan yet"}{f", {checked} checked" if checked else ""}</span>{status_tag(con, c)}</div>')
    return page("Bakes", f"""<h1>Bakes</h1>{P.notice(app)}{flag(err)}{rows or '<p>No bakes yet. Add the Saturday you bake.</p>'}
<h2>Add a bake</h2><form method="post"><div class="row"><label for="d">Bake Saturday</label>
<input id="d" type="date" name="bake_date" required value="{e(form.get('bake_date', R.suggest_date()))}"><button>Add bake</button></div></form>
<p class="dim">Version {e(__version__)}</p>""")


def home_post(app, con, args, form):
    return f"/cycle/{R.add_cycle(con, form.get('bake_date', ''))}"


def cycle_page(app, con, args, form, err):
    c = get_cycle(con, args[0])
    cid = c["id"]
    plan = {b["batch_no"]: b for b in R.batches(con, cid)}
    past, logs = R.is_past(c), ""
    for key in R.keys(con, cid):  # while a bake is on, all of this is entered on the sheets
        st = R.load(con, c, key)
        if not past and st["batch"]:
            continue
        u, name = st["unaccounted"], STYLE_NAME[st["style"]] + (f", container {st['batch']}" if st["batch"] else ", not in the plan")
        logs += (f'<div class="row"><a href="/cycle/{cid}/record/{key}">{e(name)}</a>'
                 f'<span class="{"tag" if st["status"] == "partial" else "dim"}">{st["status"].capitalize()}</span>'
                 + (f'<span class="tag">{u} unaccounted</span>' if u else "") + "</div>")
    if past and plan:
        planner = "".join(f'<div class="row"><span>Container {n}</span><span>{e(STYLE_NAME[b["style"]])}, {b["loaves"]} loaves</span></div>'
                          for n, b in plan.items())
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
        planner = saved_form(app, planner, plan, form)
    total = sum(b["loaves"] for b in plan.values())
    over = "".join(flag(w) for w in O.warnings(con, c)) if not past else ""
    sale = sum(O.ordered(con, cid).values())
    order_link = f'<a class="button quiet" href="/cycle/{cid}/orders">Orders ({sale} loaves)</a> '
    if sale:
        order_link += f'<a class="button quiet" href="/cycle/{cid}/delivery">Packing and delivery</a> '
    links = (f'<p><a class="button" href="/cycle/{cid}/prep">Preparation sheet</a> {order_link}'
             f'<a class="button quiet" href="/cycle/{cid}/quality">Quality check</a> '
             f'<a class="button quiet" href="/cycle/{cid}/schedule">Friday schedule</a></p>') if plan else f"<p>{order_link}</p>"
    log_part = f"<h2>What was recorded</h2>{logs}" if logs else ""
    plan_part = (f'<h2>Plan: {total} loaves</h2><p class="dim">Enter the style and loaves for each container, in mixing order. '
                 f"One style per container, up to 8 loaves. Orders add their loaves here by themselves until Thursday 18:00.</p>{over}{planner}")
    return page(dates(c), f"""<h1>{e(dates(c))}</h1>{flag(err)}
{status_bar(con, c)}{links}{log_part + plan_part if plan else plan_part + log_part}<h2>Delete</h2><p><a class="button quiet" href="/cycle/{cid}/delete">Delete this bake…</a></p>""", [("Bakes", "/"), (dates(c), None)])


ONE = {"containers in the plan": "container in the plan", "finished steps": "finished step", "weighed ingredients": "weighed ingredient",
       "bake records": "bake record", "quality checks": "quality check"}


def delete_page(app, con, args, form, err):
    c = get_cycle(con, args[0])
    cid = c["id"]
    words = {"confirmed": "", "waiting": ", waiting", "cancelled": ", cancelled"}
    orders = con.execute('SELECT o.*, cu.name, (SELECT SUM(qty) FROM order_line WHERE order_id=o.id) n FROM "order" o JOIN customer cu ON cu.id=o.customer_id '
                         "WHERE o.bake_cycle_id=? ORDER BY o.id", (cid,)).fetchall()
    some = f"{len(orders)} {'order' if len(orders) == 1 else 'orders'}"
    lost = "".join(f"<li>{k} {ONE[w] if k == 1 else w}</li>" for w, k in R.contents(con, cid))
    listed = "".join(f'<li><a href="/orders/{o["id"]}">#{o["id"]} {e(o["name"])}</a>: {o["n"] or 0} {"loaf" if o["n"] == 1 else "loaves"}{words[o["status"]]}</li>' for o in orders)
    order_part = (f'<h2>{some} will be deleted too</h2><ul>{listed}</ul><p>To keep an order, open it and choose another bake first. Nobody is told anything.</p>'
                  f'<p><label><input type="checkbox" name="orders" value="{len(orders)}" required> Also delete {"this order" if len(orders) == 1 else f"these {some}"}</label></p>') if orders else ""
    return page("Delete bake", f"""<h1>Delete the bake of {e(dates(c))}?</h1>{flag(err)}
<form method="post">{f"<p>This is deleted with it:</p><ul>{lost}</ul>" if lost else "<p>Nothing is planned or recorded for it.</p>"}{order_part}
<p>Customers, recipes, step times and prices stay. A copy of the whole book is saved first, under <strong>Backup</strong>.</p>
<p><button>Delete this bake</button> <a class="button quiet" href="/cycle/{cid}">Keep it</a></p></form>""",
                [("Bakes", "/"), (dates(c), f"/cycle/{cid}"), ("Delete", None)])


def delete_post(app, con, args, form):
    c = get_cycle(con, args[0])
    n = con.execute('SELECT COUNT(*) FROM "order" WHERE bake_cycle_id=?', (c["id"],)).fetchone()[0]
    if n and form.get("orders") != str(n):  # also when an order came in after the page was opened
        raise BookError("This bake has orders. Check the list and tick the box to delete them too.")
    app.backups.before_delete(c["bake_date"])
    R.delete_cycle(con, c["id"])
    return "/"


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
                    f'<a href="/cycle/{c["id"]}">Choose a style for each container</a> first.</p>', crumbs_for(c, "Friday schedule"))
    end = S.finish(rows)
    body = "".join(f'<tr><td>{"" if r["known"] else "~"}{S.clock(r["start"])}–{S.clock(r["end"])}<td>B{r["batch"]}'
                   f'<td>{e(STYLE_NAME[r["style"]])}<td>{r["step"]}. {e(r["action"])}</tr>' for r in rows)
    guess = "" if all(r["known"] for r in rows) else '<p class="dim">~ uses a placeholder time. Check it against your process.</p>'
    return page("Friday schedule", f"""<h1>Friday schedule, {e(dates(c))}</h1>
<p>Last dough in the fridge at <strong>{S.clock(end)}</strong>.</p>{flag("This finishes after 02:30.") if end > S.LATEST else ""}
<table class="times"><thead><tr><th>Time<th>Batch<th>Style<th>Step</thead><tbody>{body}</tbody></table>{guess}
<div class="noprint"><p><button data-print="1">Print</button> <button class="quiet" data-copy="txt">Copy as text</button></p>
<textarea id="txt" readonly rows="6" aria-label="Schedule as plain text">{e(S.plain_text(rows, c["bake_date"], STYLE_NAME))}</textarea>
<p><a href="/durations">Change step times</a> or <a href="/cycle/{c['id']}">change the plan</a></p></div>""", crumbs_for(c, "Friday schedule"))


BAKE_DAY = {"preheat_minutes": ("Preheat, minutes", 0, 600), "top_c": ("Preheat top deck, °C", 0, 400),
            "bottom_c": ("Preheat bottom deck, °C", 0, 400), "load_loaves": ("Loaves in each load", 1, 28),
            "load_minutes": ("One load, fridge to out of the oven, minutes", 1, 600)}


def durations_page(app, con, args, form, err):
    saved, rows = stages(con), ""
    for k, (label, _, known) in S.STAGES.items():
        est = ("e_" + k in form) if form else saved[k]["is_estimate"]
        rows += (f'<div class="row"><label for="{k}">{e(label)}{"" if known else " <span class=dim>(placeholder)</span>"}</label>'
                 f'<input id="{k}" type="number" min="0" max="600" name="{k}" required value="{e(form.get(k, saved[k]["minutes"]))}">'
                 f'<label><input type="checkbox" name="e_{k}"{" checked" if est else ""}> Estimate</label></div>')
    s = con.execute("SELECT * FROM bake_setting").fetchone()
    oven = "".join(f'<div class="row"><label for="{k}">{e(label)}</label><input id="{k}" type="number" min="{lo}" max="{hi}" name="{k}" '
                   f'required value="{e(form.get(k, s[k]))}"></div>' for k, (label, lo, hi) in BAKE_DAY.items())
    end = S.finish(S.build(dict(enumerate(STYLE_NAME, 1)), {k: r["minutes"] for k, r in saved.items()}))
    return page("Step times", at="/durations", body=f"""<h1>Step times in minutes</h1>{flag(err)}
<p>With four batches from 18:00, the last dough is in the fridge at <strong>{S.clock(end)}</strong>.</p>
{flag("This finishes after 02:30.") if end > S.LATEST else ""}
<p class="dim">Clear Estimate once you have timed a step. Placeholders were not in the requirements.</p>
{saved_form(app, f'<form method="post">{rows}<h2>Bake day</h2>{oven}<div class="save"><button>Save and recalculate</button></div></form>', True, form)}""")


def durations_post(app, con, args, form):
    for k, (label, _, _) in S.STAGES.items():
        v, est = R.parse(k, form.get(k, ""), "int", 0, 600, label), "e_" + k in form
        if v is None:
            raise BookError(f"{label}: enter the minutes.")
        con.execute("UPDATE stage_duration SET minutes=?, is_estimate=?, updated_at=? "
                    "WHERE stage=? AND (minutes!=? OR is_estimate!=?)", (v, est, db.now().isoformat(), k, v, est))
    for k, (label, lo, hi) in BAKE_DAY.items():
        v = R.parse(k, form.get(k, ""), "int", lo, hi, label)
        if v is None:
            raise BookError(f"{label}: enter a number.")
        con.execute(f"UPDATE bake_setting SET {k}=?", (v,))
    return "/durations"


# ---- R1 bake record of one container ----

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


def get_record(con, c, key):
    st = R.load(con, c, key)
    if not st:
        raise NotFound
    return st


def record_page(app, con, args, form, err):
    c, key = get_cycle(con, args[0]), args[1]
    st = get_record(con, c, key)
    cid, past, style = c["id"], R.is_past(c), st["style"]
    here = f"/cycle/{cid}/record/{key}"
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
    for k in R.keys(con, cid):
        other = R.load(con, c, k)
        vals = {f: R.show(f, other["current"][f]) for f in SHARED if other["current"][f] is not None}
        if k != key and vals:
            fill = (f'<p><button type="button" class="quiet" data-fill="{e(json.dumps(vals))}">'
                    f'Copy oven, room and levain values from {e(STYLE_NAME[other["style"]])}</button></p>')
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
            elif f in st["derived"]:
                body += f'<div class="row"><span>{e(R.label(f, style))}</span><span>{e(val)} <small class="dim">from the sheets</small></span></div>'
            else:
                editable = True
                body += field_row(f, style, form.get(f, val), form.get("o_" + f, val))
    sheet = f"""<form method="post" data-log>{fill if editable else ''}{body}{'<div class="save"><button>Save</button></div>' if editable else ''}</form>"""
    # A past bake already shows its values as text with Correct; its blanks can still be filled in.
    sheet = saved_form(app, sheet, editable and not past and any(x is not None for x in st["current"].values()), form)
    notes = "".join(
        f'<p class="text"><strong>{e(R.label(n["field"], style))}</strong>: '
        f'{e(R.show(n["field"], R.typed(n["field"], n["old_value"])) or "blank")} → {e(R.show(n["field"], R.typed(n["field"], n["new_value"])))}. '
        f'{e(n["note"])} <span class="dim">{e(n["noted_at"][:16].replace("T", " "))}</span></p>' for n in st["notes"])
    plan = f"{st['loaves']} loaves planned" if st["batch"] else "not in the plan"
    name = STYLE_NAME[style] + (f", container {st['batch']}" if st["batch"] else "")
    return page(name, f"""<h1>{e(name)}</h1>
<p class="dim">{plan}. Step times are when each step was finished.</p>
{flag(err)}{status}{recon}{'<p class="dim">Past bake: recorded values can only be corrected with a note.</p>' if past else ''}
{sheet}
{'<h2>Change history</h2>' + notes if notes else ''}<p><a href="/history/{style}">Compare the last three bakes</a></p>""", crumbs_for(c, name))


def record_post(app, con, args, form):
    c = get_cycle(con, args[0])
    get_record(con, c, args[1])
    R.save(con, c, args[1], form)
    return f"/cycle/{c['id']}/record/{args[1]}"


def correct_page(app, con, args, form, err):
    c, key, f = get_cycle(con, args[0]), args[1], args[2]
    st = get_record(con, c, key)
    style = st["style"]
    if f not in R.fields_for(style):
        raise NotFound
    cur = R.show(f, st["current"][f])
    kind, val = R.FIELDS[f][1], e(form.get("value", cur))
    box = (f'<textarea id="v" name="value" required>\n{val}</textarea>' if kind == "text" else
           f'<input id="v" name="value" required type="{"time" if kind == "time" else "text"}" value="{val}">')
    return page("Correct a value", f"""<h1>Correct: {e(R.label(f, style))}</h1>{flag(err)}
<p class="text">Recorded value: <strong>{e(cur)}</strong>. It stays visible in the change history.</p>
<form method="post"><p><label for="v">Corrected value</label><br>{box}</p>
<p><label for="n">Why it changed</label><textarea id="n" name="note" required>{e(form.get("note", ""))}</textarea></p>
<button>Add correction</button> <a href="/cycle/{c['id']}/record/{key}">Cancel</a></form>""",
                crumbs_for(c, STYLE_NAME[style] + (f", container {st['batch']}" if st["batch"] else ""), f"record/{key}", "Correct a value"))


def correct_post(app, con, args, form):
    c = get_cycle(con, args[0])
    get_record(con, c, args[1])
    if not R.is_past(c):
        raise BookError("This bake is not past yet. Change the value where it was entered.")
    R.correct(con, c, args[1], args[2], form.get("value", ""), form.get("note", ""))
    return f"/cycle/{c['id']}/record/{args[1]}"


def history_page(app, con, args, form, err):
    style = args[0]
    need_style(style)
    bakes, tabs = R.history(con, style), style_tabs("/history", style)
    if not bakes:
        return page("History", at="/history/country", body=f"<h1>History</h1>{tabs}<p>No {e(STYLE_NAME[style])} bake has been logged yet.</p>")
    head = "".join(f'<th><a href="/cycle/{b["cycle"]["id"]}/record/{b["key"]}">{e(b["cycle"]["bake_date"])}</a>{"<br>Container %d" % b["batch"] if b["batch"] else ""}'
                   f'{"<br><span class=tag>Partial</span>" if b["status"] == "partial" else ""}' for b in bakes)
    lost = "".join("<td>–" if b["unaccounted"] is None else
                   f'<td{" class=tag" if b["unaccounted"] else ""}>{b["unaccounted"]}' for b in bakes)
    from .quality import checks, gallery
    seen = [[q for q in checks(con, b["cycle"]["id"]) if (q["batch_no"], q["style"]) == (b["batch"], style)] for b in bakes]
    rows = "<tr><th scope=row>Photos" + "".join(
        "<td>" + (gallery([p for q in s for p in q["photos"]], f'{STYLE_NAME[style]} {b["cycle"]["bake_date"]}') or "–")
        for s, b in zip(seen, bakes))
    rows += "<tr><th scope=row>Quality notes" + "".join(
        '<td class="text">' + (e("\n\n".join(q["notes"] for q in s if q["notes"])) or "–") for s in seen)
    for f in R.fields_for(style):
        rows += f"<tr><th scope=row>{e(R.label(f, style))}"
        for b in bakes:
            rows += f'<td class="text">{e(R.show(f, b["current"][f])) or "–"}'
            if b["delta"].get(f):
                rows += f'<small>{e(b["delta"][f])}</small>'
            if b["current"][f] != b["original"][f]:
                rows += f'<small>was {e(R.show(f, b["original"][f]))}</small>'
    return page("History", at="/history/country", body=f"""<h1>History</h1>{tabs}<p class="dim">Newest first. The smaller figure is the change from the column to its right.</p>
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
    return page("Backup", at="/backup", body=f"""<h1>Backup</h1>{flag(err)}
<p>A copy is written after midnight for each day you use the app, and when you stop it. The last {KEEP} days are kept.</p>
<form method="post"><button>Back up now</button></form><h2>Copies</h2>{rows or '<p>No copies yet.</p>'}
<p class="dim text">Stored in {e(app.backups.dir)}. They are on the same disk as the book, so copy the folder elsewhere from time to time.</p>
<p class="dim text">Loaf photos are not inside these copies. They stay in {e(app.book.parent / "photos")}; copy that folder too.</p>
<p class="dim text">Facebook messages are not inside these copies. After moving to a new computer, connect your Page again to bring in the latest ones.</p>""")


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
{'<div class="note"><p><strong>Facebook chats stay as they are.</strong> Messages are not in the book or its copies. Chats you linked to a customer after this copy may need linking again.</p></div>' if FB["tab"] else ""}
<form method="post"><p><label><input type="checkbox" name="sure" value="yes" required> Replace the current book with this copy</label></p>
<button>Replace book</button> <a href="/backup">Cancel</a></form>""", [("Backup", "/backup"), ("Restore", None)])


def restore_post(app, con, args, form):
    if form.get("sure") != "yes":
        raise BookError("Tick the box to confirm the replacement.")
    cuts = app.fb.before_restore(con)
    con.close()  # Windows cannot replace a file that is open
    app.backups.restore(args[0])
    app.fb.after_restore(cuts, args[0])
    return "/backup/done"


def restored_page(app, con, args, form, err):
    return page("Book replaced", "<h1>Book replaced</h1><p>These are the counts in the book now.</p>"
                + count_table([("Current book", db.counts(app.book))]) + '<p><a class="button" href="/">Open the bakes</a></p>', [("Backup", "/backup"), ("Book replaced", None)])
