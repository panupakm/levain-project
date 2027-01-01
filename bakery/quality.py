"""Quality check: one entry per loaf looked at, with the container it came from, scores and photos."""
import re
import secrets

from . import db, prep as P, records as R
from .db import BookError, STYLE_NAME
from .screens import NotFound, crumbs_for, dates, e, flag, get_cycle, page, saved_form

SCORES = {"crust": ("Crust", "crust_score"), "crumb": ("Crumb", "crumb_score"), "overall": ("Overall", "overall_score")}
COUNTS = {"loaves_good": "Good", "loaves_reject": "Reject", "sold": "Sold", "kept_home": "Kept"}
PHOTO_NAME = re.compile(r"[a-z0-9-]+\.(jpg|png|webp)")
MAX_PHOTOS = 10


# ---- data ----

def averages(con, cid, batch_no, style):
    """{bake record field: average over this container's checks}"""
    row = con.execute("SELECT AVG(crust) crust_score, AVG(crumb) crumb_score, AVG(overall) overall_score, "
                      "AVG(weight_g) loaf_weight_post_bake_g FROM quality_check WHERE bake_cycle_id=? AND batch_no=? AND style=?",
                      (cid, batch_no, style)).fetchone()
    return {k: round(row[k], 1) for k in row.keys() if row[k] is not None}


def checks(con, cid):
    """Newest first, each with its photos."""
    return [{**c, "photos": photos(con, c["id"])} for c in
            con.execute("SELECT * FROM quality_check WHERE bake_cycle_id=? ORDER BY id DESC", (cid,)).fetchall()]


def photos(con, check_id):
    return con.execute("SELECT * FROM quality_photo WHERE check_id=? ORDER BY id", (check_id,)).fetchall()


def folder(app):
    return app.book.parent / "photos"


def kind_of(data):
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    raise BookError("That photo type cannot be saved. Use a JPEG, PNG or WebP photo.")


def add_photos(app, con, cid, check_id, files):
    """Files sit beside the book, so the daily copies of the book stay small."""
    files = [f for f in files if f]
    if len(files) + len(photos(con, check_id)) > MAX_PHOTOS:
        raise BookError(f"One loaf can have up to {MAX_PHOTOS} photos.")
    kinds = [kind_of(f) for f in files]  # refuse before anything is written
    for data, kind in zip(files, kinds):
        name = f"{cid}-{check_id}-{secrets.token_hex(8)}.{kind}"
        folder(app).mkdir(exist_ok=True)
        with open(folder(app) / name, "xb") as out:
            out.write(data)
        con.execute("INSERT INTO quality_photo (check_id, name, added_at) VALUES (?,?,?)",
                    (check_id, name, db.now().isoformat()))


def values(con, cid, form):
    b = con.execute("SELECT * FROM batch WHERE bake_cycle_id=? AND batch_no=?", (cid, form.get("container", ""))).fetchone()
    if not b:
        raise BookError("Choose the container this loaf came from.")
    out = {"batch_no": b["batch_no"], "style": b["style"],
           "weight_g": R.parse("", form.get("weight", ""), "int", 1, 3000, "Baked weight"),
           "notes": R.parse("", form.get("notes", ""), "text", 0, 0, "Notes")}
    for k, (name, _) in SCORES.items():
        out[k] = R.parse("", form.get(k, ""), "int", 1, 5, name)
    return out


def get_check(con, c, text):
    q = con.execute("SELECT * FROM quality_check WHERE id=? AND bake_cycle_id=?", (int(text), c["id"])).fetchone()
    if not q:
        raise NotFound
    return q


# ---- screens ----

def sub_tabs(con, cid, on):
    n = con.execute("SELECT COUNT(*) FROM quality_check WHERE bake_cycle_id=?", (cid,)).fetchone()[0]
    return '<div class="tabs days sub noprint" id="sub">' + "".join(
        f'<a href="/cycle/{cid}/{where}"{" aria-current=page" if on == key else ""}>{label}</a>'
        for key, where, label in (("bake", "prep/bake", "Baking"), ("quality", "quality", f"Quality check ({n})"))) + "</div>"


def gallery(rows, alt, remove=False):
    out = "".join(f'<figure><a href="/photo/{e(p["name"])}"><img src="/photo/{e(p["name"])}" alt="{e(alt)}, photo {i}" loading="lazy"></a>'
                  + (f'<label><input type="checkbox" name="x_{p["id"]}"> Remove</label>' if remove else "") + "</figure>"
                  for i, p in enumerate(rows, 1))
    return f'<div class="photos">{out}</div>' if out else ""


PHOTO_PICKER = """<div class="picker"><p><label class="button quiet">Take a photo<input type="file" accept="image/*" capture="environment" data-photo></label>
<label class="button quiet">Choose photos<input type="file" accept="image/*" multiple data-photo></label></p>
<input type="file" name="photo" multiple hidden><div class="photos" aria-live="polite"></div></div>"""


def score_row(k, value):
    name = SCORES[k][0]
    radios = "".join(f'<label><input type="radio" name="{k}" value="{n}" aria-label="{name} {n}"'
                     f'{" checked" if str(value) == str(n) else ""}><span>{n}</span></label>' for n in range(1, 6))
    return (f'<div class="row"><span>{name}</span><input type="radio" hidden name="{k}" value=""{"" if value else " checked"}>'
            f'<div class="scores">{radios}</div><button type="button" class="quiet" data-clear="{k}" aria-label="Clear {name}">Clear</button></div>')


def check_fields(con, cid, v):
    opts = '<option value="">Choose</option>' + "".join(
        f'<option value="{b["batch_no"]}"{" selected" if str(v.get("container", "")) == str(b["batch_no"]) else ""}>'
        f'{b["batch_no"]}: {e(STYLE_NAME[b["style"]])}</option>' for b in R.batches(con, cid))
    return (f'<div class="row"><label for="container">From container</label><select id="container" name="container" required>{opts}</select></div>'
            + "".join(score_row(k, v.get(k) or "") for k in SCORES)
            + f'<div class="row"><label for="weight">Baked weight, g</label><input id="weight" type="text" inputmode="numeric" name="weight" value="{e(v.get("weight") or "")}"></div>'
            f'<p><label for="notes">What you see, and what to change next time</label><textarea id="notes" name="notes">\n{e(v.get("notes") or "")}</textarea></p>')


def summary(q):
    bits = [f"{name} {q[k]}/5" for k, (name, _) in SCORES.items() if q[k]]
    return ", ".join(bits + ([f'{q["weight_g"]} g'] if q["weight_g"] else [])) or "No scores"


def check_table(rows, cid, past):
    """One row per checked loaf. On a phone the notes and photos go under the numbers."""
    out = ""
    for q in rows:
        name, url = f'{q["batch_no"]}: {STYLE_NAME[q["style"]]}', f'/cycle/{cid}/quality/{q["id"]}'
        cells = "".join(f'<td class="num">{q[k] or "–"}</td>' for k in SCORES)
        weight = f'{q["weight_g"]} g' if q["weight_g"] else "–"
        pics = "".join(f'<a href="/photo/{e(p["name"])}"><img src="/photo/{e(p["name"])}" alt="Container {e(name)}, photo {i}" loading="lazy"></a>'
                       for i, p in enumerate(q["photos"][:2], 1))
        more = len(q["photos"]) - 2
        if more > 0:
            pics += f'<a class="more" href="{url}" aria-label="See all {len(q["photos"])} photos">+{more}</a>'
        out += (f'<tr><th scope="row">{e(name)}<br><a href="{url}" aria-label="{"Add to" if past else "Change"} this entry, container {e(name)}">'
                f'{"Add note or photo" if past else "Open"}</a></th>{cells}<td class="num">{weight}</td>'
                f'<td class="note text">{e(q["notes"] or "")}</td><td class="pics">{pics}</td></tr>')
    if not out:
        return ""
    head = "".join(f'<th class="num">{n}</th>' for n, _ in SCORES.values())
    return (f'<h2>Checked loaves</h2><table class="checks"><thead><tr><th>Container</th>{head}<th class="num">Weight</th>'
            f'<th class="note">Notes</th><th class="pics">Photos</th></tr></thead><tbody>{out}</tbody></table>')


def count_form(app, con, c, form):
    past, rows, editable, saved = R.is_past(c), "", False, False
    for key in R.keys(con, c["id"]):
        s = R.load(con, c, key)
        if not s["batch"]:
            continue
        name = f"{s['batch']}: {STYLE_NAME[s['style']]}"
        rows += f'<tr><th scope="row">{e(name)}'
        for f, label in COUNTS.items():
            val = R.show(f, s["current"][f])
            if past and val:
                rows += f'<td><a href="/cycle/{c["id"]}/record/{key}">{val}</a>'
                continue
            editable, saved = True, saved or bool(val)
            rows += (f'<td><input type="text" inputmode="numeric" name="{key}_{f}" aria-label="Container {e(name)}, {label.lower()}" '
                     f'value="{e(form.get(f"{key}_{f}", val))}"><input type="hidden" name="{key}_o_{f}" value="{e(form.get(f"{key}_o_{f}", val))}">')
        u = s["unaccounted"]
        if u:
            rows += f'<tr><td colspan="5" class="tag">{f"{u} unaccounted" if u > 0 else f"{-u} more sold or kept than baked"} in container {s["batch"]}'
    head = "".join(f"<th>{x}" for x in COUNTS.values())
    table = (f'<form method="post" data-log="1"><input type="hidden" name="form" value="counts">'
            f'<table class="counts"><thead><tr><th>Container{head}</thead><tbody>{rows}</tbody></table>'
            + ("<p><button>Save count</button></p>" if editable else "") + "</form>")
    return "<h2>Loaf count</h2>" + saved_form(app, table, saved, form)


def quality_page(app, con, args, form, err):
    from .prep_screens import day_tabs
    c = get_cycle(con, args[0])
    cid, past = c["id"], R.is_past(c)
    if not R.batches(con, cid):
        return page("Quality check", f'<h1>Quality check</h1><p>Nothing is planned yet. <a href="/cycle/{cid}">Enter the loaves for each container</a> first.</p>',
                    crumbs_for(c, "Quality check"))
    counting = form.get("form") == "counts"
    done = check_table(checks(con, cid), cid, past)
    return page("Quality check", f"""<h1>Preparation for {e(dates(c).split(" to ")[1])}</h1>{day_tabs(con, c, "bake")}{sub_tabs(con, cid, "quality")}{flag(err)}
<h2>Check a loaf</h2><p class="dim">Add one entry for each loaf you look at. Scores go from 1 (poor) to 5 (best).</p>
<form method="post" enctype="multipart/form-data" data-log="1">{check_fields(con, cid, {} if counting else form)}{PHOTO_PICKER}<p><button>Save this loaf</button></p></form>
{done}{count_form(app, con, c, form if counting else {})}
<p class="links"><a href="/history/{R.batches(con, cid)[0]["style"]}">Compare with earlier bakes</a></p>""", crumbs_for(c, "Preparation sheet"))


def quality_post(app, con, args, form):
    c = get_cycle(con, args[0])
    cid = c["id"]
    if form.get("form") == "counts":
        for key in R.keys(con, cid):
            mine = {k[len(key) + 1:]: v for k, v in form.items() if k.startswith(key + "_")}
            R.save(con, c, key, mine)
        return f"/cycle/{cid}/quality"
    v, files = values(con, cid, form), [f for f in getattr(form, "files", []) if f]
    if not files and not any(v[k] for k in ("weight_g", "notes", *SCORES)):
        raise BookError("Add a score, a weight, a note or a photo first.")
    new = con.execute("INSERT INTO quality_check (bake_cycle_id, batch_no, style, weight_g, crust, crumb, overall, notes, created_at) "
                      "VALUES (?,?,?,?,?,?,?,?,?)", (cid, v["batch_no"], v["style"], v["weight_g"], v["crust"], v["crumb"],
                                                     v["overall"], v["notes"], db.now().isoformat())).lastrowid
    add_photos(app, con, cid, new, files)
    return f"/cycle/{cid}/quality"


def check_page(app, con, args, form, err):
    c = get_cycle(con, args[0])
    q, past = get_check(con, c, args[1]), R.is_past(c)
    name = f'Container {q["batch_no"]}, {STYLE_NAME[q["style"]]}'
    if past:
        body = (f'<p>{e(summary(q))}</p><p class="text">{e(q["notes"] or "")}</p>{gallery(photos(con, q["id"]), name)}'
                '<p class="dim">This bake is past, so what was recorded stays as it is. You can still add a note or photos.</p>'
                f'<p><label for="more">Add a note</label><textarea id="more" name="more">\n{e(form.get("more", ""))}</textarea></p>')
        remove = ""
    else:
        shown = form or {**q, "container": q["batch_no"], "weight": q["weight_g"]}
        body = check_fields(con, c["id"], shown) + gallery(photos(con, q["id"]), name, remove=bool(app.edit or form))
        remove = '<p><label><input type="checkbox" name="delete" value="yes"> Delete this whole entry</label></p>'
    boxes = (f'<form method="post" enctype="multipart/form-data" data-log="1">{body}<!--add-->{PHOTO_PICKER}{remove}<!--/add-->'
             '<p><button>Save</button></p></form>')
    return page("Checked loaf", f"""<h1>{e(name)}</h1>{flag(err)}{saved_form(app, boxes, not past, form)}""",
                crumbs_for(c, "Quality check", "quality", "Checked loaf"))


def check_post(app, con, args, form):
    c = get_cycle(con, args[0])
    q, back = get_check(con, c, args[1]), f"/cycle/{c['id']}/quality"
    if R.is_past(c):
        more = form.get("more", "").replace("\r\n", "\n").strip()
        if more:
            text = f"{q['notes']}\n\n" if q["notes"] else ""
            con.execute("UPDATE quality_check SET notes=? WHERE id=?", (f"{text}{db.now():%Y-%m-%d}: {more}", q["id"]))
    elif form.get("delete") == "yes":
        con.execute("DELETE FROM quality_photo WHERE check_id=?", (q["id"],))
        con.execute("DELETE FROM quality_check WHERE id=?", (q["id"],))
        return back
    else:
        v = values(con, c["id"], form)
        con.execute("UPDATE quality_check SET batch_no=?, style=?, weight_g=?, crust=?, crumb=?, overall=?, notes=? WHERE id=?",
                    (v["batch_no"], v["style"], v["weight_g"], v["crust"], v["crumb"], v["overall"], v["notes"], q["id"]))
        for p in photos(con, q["id"]):  # the file stays on disk, so restoring an older copy of the book still finds it
            if f"x_{p['id']}" in form:
                con.execute("DELETE FROM quality_photo WHERE id=?", (p["id"],))
    add_photos(app, con, c["id"], q["id"], getattr(form, "files", []))
    return back
