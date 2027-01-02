"""The packing and delivery sheet, loaf labels and address labels."""
from datetime import datetime

from . import orders as O, packing as K
from .db import STYLE_NAME
from .order_screens import GROUPS, area, field, get_customer, pay, with_nickname
from .screens import NotFound, crumbs_for, e, flag, get_cycle, page, saved_form

TITLES = {"pickup": "Pick up at home", "dropoff": "Delivery at location", "bike": "Bike delivery", "carrier": "Carriers"}
SHEET = "Packing and delivery"
PAPER = "<style>@page{size:A4;margin:10mm}</style>"


def grouped(rows):
    return [(TITLES[k], part) for k, kinds in GROUPS for part in [[o for o in rows if o["delivery_type"] in kinds]] if part]


def main_phone(con, c):
    return next((r["value"] for r in O.contacts(con, c["id"])["phone"]), "")


def tick(o, what, label, at, locked=False):
    when = f"<small>{datetime.fromisoformat(at):%a %H:%M}</small>" if at else ""
    return (f'<td class="pk"><label><input type="checkbox" data-save="{what}"{" checked" if at else ""}{" disabled" if locked else ""}>'
            f"<span>{label}{when}</span></label>")


def sheet_row(con, cid, o):
    c, items = get_customer(con, o["customer_id"]), O.lines(con, o["id"])
    n, how = sum(items.values()), o["delivery_type"]
    track = ""
    if how in O.BIKES + O.CARRIERS:
        track = (f'<input type="text" class="track" data-save="actual" aria-label="Tracking number or link, {e(c["name"])}" '
                 f'placeholder="Tracking number or link" value="{e(o["tracking"] or "")}" autocomplete="off">')
    links = f'<a href="/cycle/{cid}/labels/{o["id"]}">Loaf labels</a>' + (f' <a href="/cycle/{cid}/addresses/{o["id"]}">Address</a>' if how != "pickup" else "")
    check = '<br><span class="tag">Changed after packing. Check the loaves and print new labels.</span>' if o["recheck"] and not o["packed_at"] else ""
    note = f'<br><em>{e(o["notes"])}</em>' if o["notes"] else ""
    cls = ' class="done"' if o["sent_at"] else ""
    return (f'<tr id="o{o["id"]}" data-order="{o["id"]}"{cls}><td><a href="/orders/{o["id"]}">#{o["id"]} {e(with_nickname(c))}</a><br>{e(main_phone(con, c)) or "No phone number"}{check}'
            f'<td>{"<br>".join(f"{q} {e(STYLE_NAME[s])}" for s, q in items.items())}<br><strong>{n} {"loaf" if n == 1 else "loaves"}</strong>'
            f'<td><strong>{e(O.DELIVERY[how])}</strong>, {O.d_text(o["delivery_date"])}<div class="text">{e(o["address"] or "")}</div>{note}{track}<div class="noprint prints">{links}</div>'
            f'<td class="pay">{pay(con, o)}'
            + tick(o, "packed", "Packed", o["packed_at"], bool(o["sent_at"])) + tick(o, "sent", K.SENT[how], o["sent_at"]))


def summary(con, rows):
    left = dict.fromkeys(STYLE_NAME, 0)
    for o in rows:
        if not o["packed_at"]:
            for s, n in O.lines(con, o["id"]).items():
                left[s] += n
    left = {s: n for s, n in left.items() if n}
    todo = f"Still to pack: {e(O.loaves_text(left))}." if left else "Everything is packed."
    return (f'<p id="next"><strong>Packed {sum(bool(o["packed_at"]) for o in rows)} of {len(rows)} orders. '
            f'Handed over {sum(bool(o["sent_at"]) for o in rows)} of {len(rows)}.</strong><br>{todo}</p>')


def sheet_page(app, con, args, form, err):
    c = get_cycle(con, args[0])
    cid, rows = c["id"], K.rows(con, c["id"])
    out = "".join(f'<h2>{t} ({len(part)})</h2><table class="orders packs"><thead><tr><th>Customer<th>Loaves<th>Delivery<th>To pay<th>Packed<th>Handed over</thead>'
                  f'<tbody>{"".join(sheet_row(con, cid, o) for o in part)}</tbody></table>' for t, part in grouped(rows))
    waiting = con.execute("SELECT COUNT(*) FROM \"order\" WHERE bake_cycle_id=? AND status='waiting'", (cid,)).fetchone()[0]
    wait = flag(f"{waiting} waiting {'order is' if waiting == 1 else 'orders are'} not on this sheet.") if waiting else ""
    top = (f"""<p class="noprint"><a class="button" href="/cycle/{cid}/labels">Loaf labels</a> <a class="button" href="/cycle/{cid}/addresses">Address labels</a>
<button type="button" class="quiet" data-print="1">Print this sheet</button></p>{summary(con, rows)}""" if rows else "<p>No confirmed orders for this bake yet.</p>")
    return page(SHEET, f'<h1>{SHEET}, bake of {O.d_text(c["bake_date"])}</h1>{flag(err)}{wait}{top}<div id="sheet" data-url="/cycle/{cid}/delivery">{out}</div>',
                crumbs_for(c, SHEET))


def sheet_post(app, con, args, form):
    c = get_cycle(con, args[0])
    if not form.get("order", "").isdigit():
        raise NotFound
    what = form.get("what")
    K.save(con, c["id"], int(form["order"]), "tracking" if what == "actual" else what, form.get("value", ""))
    return f"/cycle/{c['id']}/delivery"


def chosen(con, cid, oid):
    """One order, or every order that has not left yet. In the order of the sheet."""
    rows = [o for _, part in grouped(K.rows(con, cid)) for o in part]
    if not oid:
        return [o for o in rows if not o["sent_at"]]
    rows = [o for o in rows if o["id"] == int(oid)]
    if not rows:
        raise NotFound
    return rows


def only(con, rows, oid):
    return f"Only {e(get_customer(con, rows[0]['customer_id'])['name'])}'s order." if oid else "Every order that is not handed over yet."


def labels_page(app, con, args, form, err):
    c = get_cycle(con, args[0])
    rows, out, count = chosen(con, c["id"], args[1]), "", 0
    for o in rows:
        name, items = get_customer(con, o["customer_id"])["name"], O.lines(con, o["id"])
        total, i = sum(items.values()), 0
        for s, n in items.items():
            for _ in range(n):
                i += 1
                out += (f'<div class="label"><b>{e(name)}</b><span>{e(STYLE_NAME[s])}</span>'
                        f'<span class="how">{e(O.DELIVERY[o["delivery_type"]])}</span><small>{O.d_text(o["delivery_date"])}, loaf {i} of {total}</small></div>')
        count += total
    body = (f'<p>{only(con, rows, args[1])} {count} {"label" if count == 1 else "labels"}, one for each loaf. A4 paper: cut along the dashed lines.</p>'
            '<p><button type="button" data-print="1">Print</button></p>') if rows else "<p>There are no loaves left to label.</p>"
    return page("Loaf labels", f'{PAPER}<div class="noprint"><h1>Loaf labels</h1>{body}</div><div class="labels">{out}</div>',
                crumbs_for(c, SHEET, "delivery", "Loaf labels"))


def addresses_page(app, con, args, form, err):
    c = get_cycle(con, args[0])
    cid, oid, plain = c["id"], args[1], bool(args[2])
    rows = [o for o in chosen(con, cid, oid) if o["delivery_type"] != "pickup"]
    shop, out = K.shop(con), ""
    sender = ""
    if shop and not plain:
        phone = f'<span>{e(shop["phone"])}</span>' if shop["phone"] else ""
        sender = f'<div class="from"><small>From</small><b>{e(shop["name"])}</b>{phone}<span class="text">{e(shop["address"])}</span></div>'
    for o in rows:
        who = get_customer(con, o["customer_id"])
        n = sum(O.lines(con, o["id"]).values())
        out += (f'<div class="label box"><div class="to"><small>To</small><b>{e(who["name"])}</b><span>{e(main_phone(con, who))}</span><span class="text">{e(o["address"])}</span></div>'
                f'{sender}<small>{e(O.DELIVERY[o["delivery_type"]])}, {O.d_text(o["delivery_date"])}, {n} {"loaf" if n == 1 else "loaves"}</small></div>')
    here = f"/cycle/{cid}/addresses" + (f"/{oid}" if oid else "")
    tabs = (f'<div class="tabs"><a href="{here}"{"" if plain else " aria-current=page"}>With shop address</a>'
            f'<a href="{here}/plain"{" aria-current=page" if plain else ""}>Without shop address</a></div>')
    missing = flag("The shop address is not entered yet, so it is not on these labels.") if not shop and not plain else ""
    edit = f'<p><a class="button quiet" href="/cycle/{cid}/shop">{"Change" if shop else "Enter"} shop address</a></p>' if not plain else ""
    body = (f'{tabs}{missing}{edit}<p>{only(con, rows, oid)} Pick up orders have no address label. A4 paper: cut along the dashed lines.</p>'
            '<p><button type="button" data-print="1">Print</button></p>') if rows else "<p>There are no boxes left to address. Pick up orders have no address label.</p>"
    return page("Address labels", f'{PAPER}<div class="noprint"><h1>Address labels</h1>{body}</div><div class="labels boxes">{out}</div>',
                crumbs_for(c, SHEET, "delivery", "Address labels"))


def shop_page(app, con, args, form, err):
    was = K.shop(con)
    v = lambda k: form.get(k, (was[k] if was else "") or "")
    crumbs = crumbs_for(get_cycle(con, args[0]), SHEET, "delivery", "Shop address") if args[0] else [("Orders", "/orders"), ("Shop address", None)]
    boxes = f"""<form method="post" data-log>{field("name", "Shop name", v("name"))}{field("phone", "Phone number", v("phone"), "tel")}{area("address", "Shop address", v("address"))}
<p class="save"><button>Save shop address</button></p></form>"""
    return page("Shop address", f"""<h1>Shop address</h1>{flag(err)}<p class="dim">Printed as the sender on address labels. You can also print labels without it.</p>
{saved_form(app, boxes, was, form)}""", crumbs)


def shop_post(app, con, args, form):
    K.save_shop(con, form)
    return f"/cycle/{get_cycle(con, args[0])['id']}/addresses" if args[0] else "/orders"
