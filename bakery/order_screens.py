"""Screens for customers and orders."""
import json
import secrets
from datetime import date, timedelta

from . import db, orders as O, records as R
from .db import STYLE_NAME
from .screens import status_tag as stage_tag
from .screens import ADD, FB, NotFound, crumbs_for, dates, e, flag, get_cycle, page, saved_form

CUSTOMERS, ORDERS = ("Customers", "/customers"), ("Orders", "/orders")
# The Enter key presses the first button of a form; this keeps it from picking "Same person" or "Save as waiting".
ENTER = '<button style="display:none" tabindex="-1" aria-hidden="true">Save</button>'
GROUPS = [("pickup", ("pickup",)), ("dropoff", ("dropoff",)), ("bike", O.BIKES), ("carrier", O.CARRIERS)]


def get_customer(con, cid):
    c = O.customer(con, int(cid))
    while c and c["merged_into"]:
        c = O.customer(con, c["merged_into"])
    if not c:
        raise NotFound
    return c


def get_order(con, oid):
    o = O.order(con, int(oid))
    if not o:
        raise NotFound
    return o


def about(con, c):
    """Phone and names on one line."""
    k = O.contacts(con, c["id"])
    return ", ".join([r["value"] for r in k["phone"]] + [f"LINE {r['value']}" for r in k["line"]] + [f"Facebook {r['value']}" for r in k["facebook"]])


def who_line(con, c):
    """The line under a name where a person is looked for or chosen: nickname, then phone and names."""
    nick, rest = f"Nickname {c['nickname']}" if c["nickname"] else "", about(con, c)
    return f"{nick}, {rest or 'no phone number'}" if nick else rest or "No phone number"


def with_nickname(c):
    """For the shop's own lists. Never for labels, messages or anything a customer or courier gets."""
    return f"{c['name']} ({c['nickname']})" if c["nickname"] else c["name"]


def search_text(con, rows):
    """{customer id: what the search box looks in}. One value per line, so a search never runs from one into the next."""
    found = {c["id"]: [c["name"]] + ([c["nickname"]] if c["nickname"] else []) for c in rows}
    for k in con.execute("SELECT customer_id, value FROM customer_contact"):
        if k["customer_id"] in found:
            found[k["customer_id"]].append(k["value"])
    return {cid: "\n".join(values) for cid, values in found.items()}


SEARCH = ('<div class="field"><label for="find">Search by name, nickname, phone, LINE or Facebook name</label>'
          '<input id="find" type="search" data-find autocomplete="off"></div>')


def field(name, label, value="", kind="text", extra=""):
    return f'<div class="field"><label for="{name}">{e(label)}</label><input id="{name}" name="{name}" type="{kind}" value="{e(value)}"{extra}></div>'


def area(name, label, value=""):
    return f'<div class="field"><label for="{name}">{e(label)}</label><textarea id="{name}" name="{name}">\n{e(value)}</textarea></div>'


def radios(name, legend, options, chosen):
    return (f'<fieldset class="pick"><legend>{e(legend)}</legend>' + "".join(
        f'<label><input type="radio" name="{name}" value="{e(v)}"{" checked" if str(v) == str(chosen) else ""}><span>{e(t)}</span></label>'
        for v, t in options) + "</fieldset>")


def pay(con, o):
    goods, fee, total = O.money(con, o)
    if fee is None:
        return f'Loaves {goods:,}<br>Delivery <span class="tag">Fee pending</span><br><strong>{total:,} THB + bike fee</strong>'
    return f"Loaves {goods:,}<br>Delivery {fee:,}<br><strong>{total:,} THB</strong>"


def people(con, rows, href):
    """A searchable list. href(customer) gives the address each name opens."""
    if not rows:
        return '<p class="dim">No customers yet.</p>'
    found = search_text(con, rows)
    items = "".join(f'<li data-text="{e(found[c["id"]])}"><a href="{href(c)}">{e(c["name"])}<small>{e(who_line(con, c))}</small></a>'
                    for c in rows)
    return (SEARCH + f'<ul class="people">{items}</ul><p id="none" class="dim" hidden>No one matches.</p>')


# ---- customers ----

def order_tabs(at):
    n = FB["news"]
    count = f'<span class="count">{n}<span class="sr"> new</span></span>' if n else ""
    tabs = (ORDERS, ("Chats", "/chats"), CUSTOMERS) if FB["tab"] else (ORDERS, CUSTOMERS)
    return '<div class="seg" role="navigation" aria-label="Orders and customers">' + "".join(
        f'<a href="{href}"{" aria-current=page" if href == at else ""}>{label}{count if href == "/chats" else ""}</a>' for label, href in tabs) + "</div>"


def customers_page(app, con, args, form, err):
    return page("Customers", f"""{order_tabs("/customers")}<h1>Customers</h1>
<p><a class="button" href="/customers/new">Add customer</a></p>{people(con, O.customers(con), lambda c: f"/customers/{c['id']}")}""", at="/customers")


def same_person(con, form, err):
    """After a refused new customer: the people it may be."""
    found = ""
    if err:
        try:
            who = O.matches(con, form)
        except db.BookError:
            who = []
        for c, why, _ in who:
            found += (f'<div class="row"><span><strong>{e(c["name"])}</strong><br><span class="dim">{e(who_line(con, c) if c["nickname"] else about(con, c))}<br>{e(", ".join(why).capitalize())}</span></span>'
                      f'<button name="use" value="{c["id"]}">Same person</button></div>')
        if who and not who[0][2]:
            found += '<p><button class="quiet" name="different" value="1">Someone else: add as new</button></p>'
        elif who:
            found += '<p class="dim">A phone number belongs to one customer only.</p>'
    return found


def new_customer_page(app, con, args, form, err):
    """Adds a person; from Orders it first offers the people already in the book."""
    ordering, found = args[0] == "orders", same_person(con, form, err)
    v = lambda k: form.get(k, "")
    add = f"""<form method="post" data-log>{ENTER}{flag(err)}{found}
{field("name", "Name", v("name"), extra=' autocomplete="off"')}{field("nickname", "Nickname", v("nickname"), extra=' autocomplete="off"')}
{field("phone", "Phone number", v("phone"), "tel", ' autocomplete="off"')}
{field("line", "LINE name", v("line"), extra=' autocomplete="off"')}{field("facebook", "Facebook name", v("facebook"), extra=' autocomplete="off"')}
{area("address", "Delivery address", v("address"))}
<p><button>{"Add and continue to the order" if ordering else "Add customer"}</button></p></form>"""
    if not ordering:
        return page("Add customer", f"<h1>Add customer</h1><p class='dim'>Only the name is needed. The rest can be added later.</p>{add}", [CUSTOMERS, ("Add customer", None)])
    if err:
        return page("Add order", f"<h1>New customer</h1>{add}", [ORDERS, ("Add order", "/orders/new"), ("New customer", None)])
    rows = O.customers(con)
    listed = people(con, rows, lambda c: f"/customers/{c['id']}/order") + "<h2>New customer</h2>" if rows else ""
    return page("Add order", f"<h1>Who is the order for?</h1>{listed}<p class='dim'>Only the name is needed. The rest can be added later.</p>{add}", [ORDERS, ("Add order", None)])


def new_customer_post(app, con, args, form):
    cid = O.add_customer(con, form)
    return f"/customers/{cid}" + ("/order" if args[0] == "orders" else "")


def history(con, cid):
    rows = con.execute('SELECT * FROM "order" WHERE customer_id=? ORDER BY delivery_date DESC, id DESC', (cid,)).fetchall()
    if not rows:
        return '<p class="dim">No orders yet.</p>'
    total = sum(sum(O.lines(con, o["id"]).values()) for o in rows if o["status"] == "confirmed")
    body = "".join(f'<tr><td><a href="/orders/{o["id"]}">#{o["id"]}, {O.d_text(o["delivery_date"])}</a>{status_tag(con, o)}<td>{e(O.loaves_text(O.lines(con, o["id"])))}'
                   f'<td>{e(O.DELIVERY[o["delivery_type"]])}, from {e(O.CHANNELS[o["channel"]])}<td class="pay">{pay(con, o)}' for o in rows)
    return (f'<p class="dim">{len(rows)} {"order" if len(rows) == 1 else "orders"}, {total} loaves confirmed.</p>'
            f'<table class="orders"><thead><tr><th>Delivery date<th>Loaves<th>Delivery<th>To pay</thead><tbody>{body}</tbody></table>')


def customer_page(app, con, args, form, err):
    c = get_customer(con, args[0])
    cid, v, parts = c["id"], lambda k, d="": form.get(k, d), ""
    for kind, rows in O.contacts(con, cid).items():
        label, t = O.CONTACTS[kind], "tel" if kind == "phone" else "text"
        for i, r in enumerate(rows):
            parts += field(f"k_{r['id']}", label if not i else f"{label} {i + 1}", v(f"k_{r['id']}", r["value"]), t)
        if not rows:
            parts += field(kind, label, v(kind), t)
    spare = ""
    for kind, rows in O.contacts(con, cid).items():
        if rows:
            spare += field(kind, "Another " + O.CONTACTS[kind].replace("Phone", "phone"), v(kind), "tel" if kind == "phone" else "text")
    for i, a in enumerate(O.addresses(con, cid)):
        parts += area(f"a_{a['id']}", f"Delivery address {i + 1}", v(f"a_{a['id']}", a["address"]))
    parts += ADD.format(area("address", "Add a delivery address", v("address"))) + area("notes", "Notes", v("notes", c["notes"] or ""))
    more = ADD.format(f"<details><summary>Add another phone, LINE or Facebook name</summary>{spare}</details>") if spare else ""
    details = f"""<form method="post" data-log>{field("name", "Name", v("name", c["name"]))}{field("nickname", "Nickname", v("nickname", c["nickname"] or ""))}{parts}{more}
{ADD.format('<p class="dim">Clear a box to remove it. Orders already saved keep the address they had.</p>')}<p><button>Save details</button></p></form>"""
    nick = f'<p class="dim">Nickname {e(c["nickname"])}</p>' if c["nickname"] else ""
    return page(c["name"], f"""<h1>{e(c["name"])}</h1>{nick}{flag(err)}
<p><a class="button" href="/customers/{cid}/order">Add order</a></p>
<h2>Order history</h2>{history(con, cid)}
<h2>Details</h2>{saved_form(app, details, True, form)}
<h2>Recorded twice?</h2><p><a class="button quiet" href="/customers/{cid}/merge">Combine with another record</a></p>""", [CUSTOMERS, (c["name"], None)])


def customer_post(app, con, args, form):
    c = get_customer(con, args[0])
    O.save_customer(con, c["id"], form)
    return f"/customers/{c['id']}"


def merge_page(app, con, args, form, err):
    c = get_customer(con, args[0])
    others = [x for x in O.customers(con) if x["id"] != c["id"]]
    return page("Combine records", f"""<h1>Which record is also {e(c["name"])}?</h1>{flag(err)}
<p class="dim">You can check both before anything changes.</p>{people(con, others, lambda x: f"/customers/{c['id']}/merge/{x['id']}")}""",
                [CUSTOMERS, (c["name"], f"/customers/{c['id']}"), ("Combine records", None)])


def merge_check_page(app, con, args, form, err):
    a, b = get_customer(con, args[0]), get_customer(con, args[1])
    if a["id"] == b["id"]:
        raise NotFound
    n = lambda c: con.execute('SELECT COUNT(*) FROM "order" WHERE customer_id=?', (c["id"],)).fetchone()[0]
    col = lambda c: [c["name"], who_line(con, c) if c["nickname"] else about(con, c) or "None", "\n\n".join(x["address"] for x in O.addresses(con, c["id"])) or "None", n(c)]
    rows = "".join(f'<tr><th scope="row">{h}<td class="text">{e(x)}<td class="text">{e(y)}'
                   for h, x, y in zip(("Name", "Contact", "Addresses", "Orders"), col(a), col(b)))
    return page("Combine records", f"""<h1>Are these the same person?</h1>{flag(err)}
<table><thead><tr><td><th>Keep<th>Move into it</thead><tbody>{rows}</tbody></table>
<p>{e(b["name"])}'s orders, contacts and addresses move to {e(a["name"])}. This cannot be undone from this screen.</p>
<form method="post"><input type="hidden" name="drop" value="{b["id"]}"><p><button>Combine into {e(a["name"])}</button>
<a class="button quiet" href="/customers/{b["id"]}/merge/{a["id"]}">Keep {e(b["name"])} instead</a></p></form>""",
                [CUSTOMERS, (a["name"], f"/customers/{a['id']}"), ("Combine records", None)])


def merge_post(app, con, args, form):
    drop = form.get("drop", "")
    O.merge(con, int(args[0]), int(drop) if drop.isdigit() else 0)
    return f"/customers/{int(args[0])}"


# ---- orders ----

def calendar(sat, chosen, shown, past):
    """Two weeks around one bake. Its Saturday and the six days after it can be chosen for delivery."""
    sat = date.fromisoformat(sat)
    jobs = {sat - timedelta(days=2): ("prep", "Prep", "preparation day"), sat - timedelta(days=1): ("dough", "Dough", "dough day"), sat: ("bake", "Bake", "bake day")}
    first, cells = sat - timedelta(days=5), ""
    for i in range(14):
        d = first + timedelta(days=i)
        kind, short, long = jobs.get(d, ("", "", ""))
        tag = f'<small class="job">{short}</small>' if short else ""
        num = f'<b>{d.day}</b>{f"<i>{d:%b}</i>" if (i == 0 or d.day == 1) and not short else ""}'
        if sat <= d <= sat + timedelta(days=6):
            on = str(d) == chosen
            cells += (f'<label class="day can {kind}"><input type="radio" name="delivery_date" value="{d}" required data-text="{O.d_text(d)}" '
                      f'aria-label="Deliver on {O.d_text(d)}{", " + long if long else ""}"{" checked" if on and shown else ""}{" disabled" if past and not on else ""}>'
                      f'{num}{tag}<small class="to">Deliver</small></label>')
        else:
            cells += f'<span class="day {kind}"{f""" role="img" aria-label="{O.d_text(d)}, {long}" """ if long else " aria-hidden=true"}>{num}{tag}</span>'
    week = "".join(f"<span>{n}</span>" for n in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"))
    return (f'<fieldset class="cal" data-bake="{sat}"{"" if shown else " hidden disabled"}><legend>Delivery date</legend>'
            + ADD.format(f'<p>Tap the day the <strong>customer gets the bread</strong>: {O.d_text(sat)} to {O.d_text(sat + timedelta(days=6))}.</p>') +
            f'<div class="week" aria-hidden="true">{week}</div><div class="days14">{cells}</div>'
            '<p class="key" aria-hidden="true"><span class="prep">Preparation</span><span class="dough">Dough</span><span class="bake">Bake</span><span class="can">Can deliver</span><span class="on">Delivery date</span></p>'
            '<p class="picked" aria-live="polite"></p></fieldset>')


def bake_choice(con, form, o, past, had=None):
    """Which bake, then the delivery date on that bake's calendar. had: {bake day: note shown while that bake is chosen}."""
    own = R.cycle(con, o["bake_cycle_id"]) if o else None
    bakes = [own] if past else O.open_bakes(con)
    new = [] if past else O.new_bake_days(con)
    guess = own["bake_date"] if own else str(O.bake_day(date.fromisoformat(O.suggest_delivery(con))))
    if not past and guess not in new and guess not in [b["bake_date"] for b in bakes]:
        new = [guess] + new
    at = next((str(b["id"]) for b in bakes if b["bake_date"] == guess), "new")
    at = form.get("bake", at)
    day = next((b["bake_date"] for b in bakes if str(b["id"]) == at), None)
    sat = form.get("new_bake") if form.get("new_bake") in new else guess if guess in new else new[0] if new else None
    if not day:
        at, day = "new", sat
    chosen = form.get("delivery_date", o["delivery_date"] if o else "")
    opts = "".join(f'<option value="{b["id"]}" data-day="{b["bake_date"]}"{" selected" if str(b["id"]) == at else ""}>{O.d_text(b["bake_date"])} ('
                   f'{sum(O.ordered(con, b["id"]).values())} of {O.CONTAINERS * O.CONTAINER_MAX} loaves{", locked" if O.locked(b) else ""})</option>' for b in bakes)
    if new:
        opts += f'<option value="new"{" selected" if at == "new" else ""}>Create a new bake</option>'
    sats = "".join(f'<option value="{d}"{" selected" if d == sat else ""}>{O.d_text(d)}</option>' for d in new)
    extra = (f'<div id="newbake"{"" if at == "new" else " hidden"}><label for="new_bake">Bake day of the new bake</label><select id="new_bake" name="new_bake">{sats}</select>'
             '<p class="dim">The new bake is added when you save this order.</p></div>') if new else ""
    return (f'<p><label for="bake">Bake</label><select id="bake" name="bake">{opts}</select></p>{extra}'
            + "".join(f'<div class="note" role="status" data-had="{d}"{"" if d == day else " hidden"}>{note}</div>' for d, note in (had or {}).items())
            + "".join(calendar(d, chosen, d == day, past) for d in [b["bake_date"] for b in bakes] + new))


def order_form(con, c, form, err, o=None, had=None):
    """o: the order being changed. had: given for an order from a Facebook chat, see bake_choice. What was typed wins after an error."""
    cid, items = c["id"], O.lines(con, o["id"]) if o else {}
    past = o and R.is_past(R.cycle(con, o["bake_cycle_id"]))
    last = con.execute('SELECT * FROM "order" WHERE customer_id=? ORDER BY id DESC LIMIT 1', (cid,)).fetchone()
    have = O.contacts(con, cid)
    guess = last["channel"] if last else "line" if have["line"] else "facebook" if have["facebook"] else ""
    was = {**(dict(o) if o else {"channel": guess, "delivery_type": last["delivery_type"] if last else ""})}
    v = lambda k: form[k] if k in form else ("" if form and k in ("channel", "delivery_type", "address_id") else was.get(k) or "")
    saved = O.addresses(con, cid)
    places = [(a["id"], a["address"]) for a in saved]
    pick = form.get("address_id") or next((a["id"] for a in saved if o and a["address"] == o["address"]), None)
    if o and o["address"] and o["address"] not in [a["address"] for a in saved]:
        places.insert(0, ("keep", o["address"]))
        pick = pick or "keep"
    if not pick and last and last["address"]:
        pick = next((a["id"] for a in saved if a["address"] == last["address"]), None)
    if not pick and len(saved) == 1:
        pick = saved[0]["id"]
    lock = " readonly" if past else ""
    price = {**O.loaf_prices(con), **(O.line_prices(con, o["id"]) if o else {})}
    fee = form.get("delivery_fee", o["delivery_fee"] if o and o["delivery_type"] != "pickup" and o["delivery_fee"] is not None else "")
    rule = e(json.dumps(O.fee_rule(con)))
    qty = "".join(f'<label>{e(n)}<small>{price[s]:,} THB each</small><input data-price="{price[s]}" type="number" inputmode="numeric" min="0" max="32" name="q_{s}" value="{e(form.get(f"q_{s}", items.get(s, "")))}"{lock}></label>'
                  for s, n in STYLE_NAME.items())
    wait = ""
    if err and err.startswith(O.NO_ROOM):
        wait = ('<p><button name="wait" value="1" class="quiet">Save as waiting</button></p><p class="dim">A waiting order is kept but is not in the plan. '
                "Nobody is told anything.</p>")
    token = e(form.get("token") or secrets.token_hex(8))
    fix = "Choose a saved address, or type a new one. A new one is added to the customer." if places else "It is added to the customer."
    return f"""<form method="post" data-log>{ENTER}{flag(err)}{wait}<input type="hidden" name="token" value="{token}">
{radios("channel", "Ordered through", O.CHANNELS.items(), v("channel")) if had is None else '<input type="hidden" name="channel" value="facebook"><p class="dim">Ordered through: FB Messenger</p>'}
{bake_choice(con, form, o, past, had)}
<fieldset><legend>Loaves</legend><div class="qty">{qty}</div></fieldset>
{radios("delivery_type", "Delivery", O.DELIVERY.items(), v("delivery_type"))}
<div id="where">{radios("address_id", "Deliver to", places, pick) if places else ""}{ADD.format(area("address", "New address" if places else "Deliver to", form.get("address", "")) + f'<p class="dim">{fix}</p>')}</div>
<div id="fee">{field("delivery_fee", "Delivery fee, THB", fee, "number", f' inputmode="numeric" min="0" autocomplete="off" data-rule="{rule}" data-bikes="{" ".join(O.BIKES)}"')}
{ADD.format('<p class="dim"><span id="usual"></span> <span id="feehelp">Change it here for this order only. Leave it empty to use the usual fee, or for a bike to enter it later.</span></p>')}</div>
<div id="track">{field("tracking", "Tracking number or link", v("tracking"), extra=' autocomplete="off"')}</div>
{area("notes", "Order notes", v("notes"))}
<p id="sum" aria-live="polite"></p>
<p class="save"><button>{"Save changes" if o and o["status"] != "cancelled" else "Put this order back" if o else "Save order"}</button></p></form>"""


def new_order_page(app, con, args, form, err):
    c = get_customer(con, args[0])
    return page("Add order", f"""<h1>Order for {e(c["name"])}</h1><p class="dim">{e(who_line(con, c))}</p>{order_form(con, c, form, err)}""",
                [ORDERS, ("Add order", "/orders/new"), (c["name"], None)])


def new_order_post(app, con, args, form):
    c = get_customer(con, args[0])
    return f"/cycle/{O.order(con, O.save_order(con, c['id'], form))['bake_cycle_id']}/orders"


def status_tag(con, o):
    if o["status"] == "waiting":
        return f'<br><span class="tag">Waiting{". There is room now: open it, press Edit and save" if O.has_room(con, o) else ""}</span>'
    return '<br><span class="tag">Cancelled</span>' if o["status"] == "cancelled" else ""


def order_page(app, con, args, form, err):
    o = get_order(con, args[0])
    c, cyc = get_customer(con, o["customer_id"]), R.cycle(con, o["bake_cycle_id"])
    stop = ("" if o["status"] == "cancelled" or not (app.edit or form) else '<h2>Cancel</h2><form method="post"><p class="dim">The order stays in the history. '
            'Its loaves leave the plan unless the plan is already locked.</p><p><button class="quiet" name="cancel" value="1">Cancel this order</button></p></form>')
    from .facebook_screens import order_messages
    return page("Order", f"""<h1>Order #{o["id"]} for {e(c["name"])}</h1>{status_tag(con, o).replace("<br>", "", 1)}
<p class="dim">{e(about(con, c)) or "No phone number"}</p><p class="links"><a href="/customers/{c["id"]}">Customer and history</a></p>{saved_form(app, order_form(con, c, form, err, o), True, form)}{stop}{order_messages(app, con, o)}""",
                crumbs_for(cyc, "Orders", "orders", c["name"]))


def order_post(app, con, args, form):
    o = get_order(con, args[0])
    if form.get("cancel") == "1":
        O.cancel(con, o["id"])
    else:
        O.save_order(con, o["customer_id"], form, o["id"])
    return f"/cycle/{O.order(con, o['id'])['bake_cycle_id']}/orders"


def order_table(con, rows):
    body = ""
    for o in rows:
        c = get_customer(con, o["customer_id"])
        phones = ", ".join(r["value"] for r in O.contacts(con, c["id"])["phone"])
        how = O.DELIVERY[o["delivery_type"]] + (f", {o['tracking']}" if o["tracking"] else "")
        note = f"<br><em>{e(o['notes'])}</em>" if o["notes"] else ""
        body += (f'<tr><td><a href="/orders/{o["id"]}">#{o["id"]} {e(with_nickname(c))}</a><br>{e(phones) or "<span class=tag>No phone number</span>"}{status_tag(con, o)}'
                 f'<td>{e(O.loaves_text(O.lines(con, o["id"])))}<td>{O.d_text(o["delivery_date"])}<br><span class="dim">{e(how)}, from {e(O.CHANNELS[o["channel"]])}</span>'
                 f'<td class="text">{e(o["address"] or "")}{note}<td class="pay">{pay(con, o)}')
    return f'<table class="orders"><thead><tr><th>Customer<th>Loaves<th>Delivery<th>Where<th>To pay</thead><tbody>{body}</tbody></table>'


def bake_orders_page(app, con, args, form, err):
    c = get_cycle(con, args[0])
    cid, out = c["id"], ""
    rows = con.execute('SELECT * FROM "order" WHERE bake_cycle_id=? ORDER BY delivery_date, id', (cid,)).fetchall()
    titles = {"pickup": "Pick up at home", "dropoff": "Delivery at location", "bike": "Bike delivery", "carrier": "Carriers"}
    for key, kinds in GROUPS:
        part = [o for o in rows if o["status"] == "confirmed" and o["delivery_type"] in kinds]
        if part:
            out += f"<h2>{titles[key]} ({len(part)})</h2>{order_table(con, part)}"
    for status, title in (("waiting", "Waiting"), ("cancelled", "Cancelled")):
        part = [o for o in rows if o["status"] == status]
        if part:
            out += f'<div class="noprint"><h2>{title} ({len(part)})</h2>{order_table(con, part)}</div>'
    want, have = O.ordered(con, cid), O.planned(con, cid)
    fit = "".join(f"<tr><td>{e(n)}<td>{want[s]}<td>{have[s]}<td>{have[s] - want[s]}" for s, n in STYLE_NAME.items() if want[s] or have[s])
    sale, total = sum(want.values()), sum(have.values())
    table = (f'<div class="scroll"><table class="fit"><thead><tr><th>Loaf<th>Ordered<th>In the plan<th>Spare</thead><tbody>{fit}<tr><td><strong>Total</strong><td><strong>{sale}</strong>'
             f"<td><strong>{total}</strong><td><strong>{total - sale}</strong></tbody></table></div>") if fit else ""
    sums = [O.money(con, o) for o in rows if o["status"] == "confirmed"]
    cash = (f'<p>Confirmed orders: loaves {sum(g for g, _, _ in sums):,} + delivery {sum(f or 0 for _, f, _ in sums):,} = '
            f'<strong>{sum(t for _, _, t in sums):,} THB</strong></p>') if sums else ""
    late = sum(f is None for _, f, _ in sums)
    if late:
        cash += flag(f"{late} bike {'order has' if late == 1 else 'orders have'} no delivery fee yet, so this total is too low. Open the order to enter the fee.")
    lock = O.lock_at(c["bake_date"])
    when = "Orders no longer change the plan: it was locked on" if O.locked(c) else "Orders change the plan until"
    return page("Orders", f"""<h1>Orders for {O.d_text(c["bake_date"])}</h1>{"" if R.is_past(c) else "".join(flag(w) for w in O.warnings(con, c))}
<p class="noprint"><a class="button" href="/orders/new">Add order</a> <a class="button quiet" href="/cycle/{cid}/delivery">Packing and delivery</a> <a class="button quiet" href="/cycle/{cid}">See the plan</a>
<button type="button" class="quiet" data-print="1">Print</button></p>
{table}<p class="dim">{when} {O.d_text(lock.date())}, {lock:%H:%M}. Ideal: {O.IDEAL_SALE} for sale and {O.IDEAL_SELF} spare for yourself.</p>{cash}{out or "<p>No orders yet.</p>"}""",
                crumbs_for(c, "Orders"))


def orders_page(app, con, args, form, err):
    out = ""
    for c in con.execute('SELECT * FROM bake_cycle WHERE id IN (SELECT bake_cycle_id FROM "order") ORDER BY bake_date DESC').fetchall():
        rows = con.execute('SELECT status FROM "order" WHERE bake_cycle_id=?', (c["id"],)).fetchall()
        n, wait = (sum(r["status"] == s for r in rows) for s in ("confirmed", "waiting"))
        out += (f'<div class="row"><a href="/cycle/{c["id"]}/orders">{e(dates(c))}</a><span class="dim">{n} {"order" if n == 1 else "orders"}, '
                f'{sum(O.ordered(con, c["id"]).values())} loaves</span>{f"<span class=tag>{wait} waiting</span>" if wait else ""}{stage_tag(con, c)}</div>')
    from .facebook_screens import orders_card
    return page("Orders", f'{order_tabs("/orders")}<h1>Orders</h1>{orders_card(app, con)}<p><a class="button" href="/orders/new">Add order</a> <a class="button quiet" href="/prices">Prices and fees</a> <a class="button quiet" href="/shop">Shop address</a></p>{out or "<p>No orders yet.</p>"}', at="/orders")


def fee_text(r):
    first = "the first loaf" if r["covers"] == 1 else f"1 to {r['covers']} loaves"
    return f"{first} {r['base']:,} THB, each further loaf +{r['extra']:,} THB"


def prices_page(app, con, args, form, err):
    price, rule = O.loaf_prices(con), O.fee_rule(con)
    box = lambda name, label, value: field(name, label, form.get(name, "" if value is None else value), "number", ' inputmode="numeric" min="0" autocomplete="off"')
    boxes = f"""<form method="post" data-log><h2>One loaf</h2>{"".join(box(f"p_{s}", n, price[s]) for s, n in STYLE_NAME.items())}
<h2>Delivery fee</h2><p class="dim">Used for delivery at location, Flash, J&amp;T and other carriers. Pick up at home is free. Bike delivery stays pending until you enter the fee on the order. Now: {e(fee_text(rule))}.</p>
{"".join(box(k, n, rule[k]) for k, (n, _) in O.FEE_BOXES.items())}
<p class="save"><button>Save prices and fees</button></p></form>"""
    return page("Prices and fees", f"""<h1>Prices and fees</h1>{flag(err)}
<p class="dim">Whole THB. New orders use these. Orders already saved keep the prices and fee they have.</p>
{saved_form(app, boxes, True, form)}""", [("More", "/more"), ("Prices and fees", None)], at="/prices")


def prices_post(app, con, args, form):
    O.save_prices(con, form)
    return "/orders"
