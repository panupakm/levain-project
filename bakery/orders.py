"""Customers and orders. One person is one customer record; an order fills the containers of its bake."""
import re
import secrets
from datetime import date, datetime, time, timedelta

from . import db, records as R
from .db import BKK, BookError, STYLE_NAME

CHANNELS = {"line": "LINE", "facebook": "FB Messenger", "direct": "Direct"}
CONTACTS = {"phone": "Phone number", "line": "LINE name", "facebook": "Facebook name"}
DELIVERY = {"pickup": "Pick up at home", "dropoff": "Delivery at location",
            "lalamove": "Bike: Lalamove", "grab": "Bike: Grab", "lineman": "Bike: LINE MAN", "flash": "Flash", "jt": "J&T", "other": "Other carrier"}
BIKES, CARRIERS = ("lalamove", "grab", "lineman"), ("flash", "jt", "other")
FEE_BOXES = {"covers": ("Loaves covered by the first fee", 1), "base": ("First fee, THB", 0), "extra": ("Each further loaf, THB", 0)}
IDEAL_SALE, IDEAL_SELF, CONTAINERS, CONTAINER_MAX = 24, 2, 4, 8
NO_ROOM = "This order does not fit"


def clean(text):
    return " ".join(text.split())


def d_text(d):
    d = date.fromisoformat(d) if isinstance(d, str) else d
    return f"{d:%a} {d.day} {d:%b %Y}"


# ---- customers ----

def phone(text):
    """+66 81-234-5678 and 0812345678 are the same number."""
    digits = re.sub(r"\D", "", text)
    if not digits:
        if text.strip():
            raise BookError("Phone number: enter the digits, such as 081 234 5678.")
        return ""
    if digits.startswith("0066"):
        digits = digits[2:]
    if digits.startswith("66") and len(digits) in (10, 11, 12):
        digits = "0" + digits[2:].lstrip("0")
    if not 9 <= len(digits) <= 15:
        raise BookError("Phone number: that does not look complete. Enter it like 081 234 5678.")
    return digits


def tidy(kind, text):
    return phone(text) if kind == "phone" else clean(text)


def customer(con, cid):
    return con.execute("SELECT * FROM customer WHERE id=?", (cid,)).fetchone()


def contacts(con, cid):
    """{kind: [rows]}, oldest first. The first phone is the main one."""
    out = {k: [] for k in CONTACTS}
    for r in con.execute("SELECT * FROM customer_contact WHERE customer_id=? ORDER BY id", (cid,)):
        out[r["kind"]].append(r)
    return out


def addresses(con, cid):
    return con.execute("SELECT * FROM customer_address WHERE customer_id=? AND active=1 ORDER BY id", (cid,)).fetchall()


def customers(con):
    return con.execute("SELECT * FROM customer WHERE merged_into IS NULL ORDER BY name COLLATE NOCASE, id").fetchall()


def matches(con, form, but=None):
    """People who may be this person: [(customer, [reasons], same phone)]. Raises on a bad phone number."""
    want = {k: tidy(k, form.get(k, "")) for k in CONTACTS}
    name, out = clean(form.get("name", "")).casefold(), []
    for c in customers(con):
        if c["id"] == but:
            continue
        have = contacts(con, c["id"])
        why = [k for k in CONTACTS if want[k] and want[k].casefold() in [r["value"].casefold() for r in have[k]]]
        reasons = [{"phone": "same phone number", "line": "same LINE name", "facebook": "same Facebook name"}[k] for k in why]
        if name and name == c["name"].casefold():
            reasons.append("same name")
        if reasons:
            out.append((c, reasons, "phone" in why))
    return sorted(out, key=lambda m: not m[2])


def add_nickname(con, cid, text):
    """A person keeps the nickname they have. A different one goes into the notes."""
    c, new = customer(con, cid), clean(text or "")
    if not new or new.casefold() == (c["nickname"] or "").casefold():
        return
    if not c["nickname"]:
        con.execute("UPDATE customer SET nickname=? WHERE id=?", (new, cid))
        return
    line, notes = f"Also called {new}", c["notes"] or ""
    if line.casefold() not in [x.strip().casefold() for x in notes.splitlines()]:
        con.execute("UPDATE customer SET notes=? WHERE id=?", (f"{notes}\n{line}".strip(), cid))


def add_contact(con, cid, kind, text):
    value = tidy(kind, text)
    if not value or value.casefold() in [r["value"].casefold() for r in contacts(con, cid)[kind]]:
        return
    if kind == "phone":
        phone_is_free(con, value, cid)
    con.execute("INSERT INTO customer_contact (customer_id, kind, value) VALUES (?,?,?)", (cid, kind, value))


def phone_is_free(con, value, cid):
    owner = con.execute("SELECT c.* FROM customer_contact k JOIN customer c ON c.id=k.customer_id "
                        "WHERE k.kind='phone' AND k.value=? AND c.id<>?", (value, cid)).fetchone()
    if owner:
        raise BookError(f"{value} already belongs to {owner['name']}. If they are the same person, combine the two records.")


def add_address(con, cid, text):
    """Returns the address as saved; the same address is kept once."""
    text = "\n".join(x for x in (clean(line) for line in text.splitlines()) if x)
    if text and not con.execute("SELECT 1 FROM customer_address WHERE customer_id=? AND address=? AND active=1", (cid, text)).fetchone():
        con.execute("INSERT INTO customer_address (customer_id, address) VALUES (?,?)", (cid, text))
    return text


def add_customer(con, form):
    """Creates a person, or adds what was typed to the existing person the user picked (form['use'])."""
    use = form.get("use", "")
    if use:
        c = customer(con, int(use)) if use.isdigit() else None
        if not c or c["merged_into"]:
            raise BookError("That customer is no longer in the list. Try again.")
        cid = c["id"]
    else:
        name = clean(form.get("name", ""))
        if not name:
            raise BookError("Enter the customer's name.")
        found = matches(con, form)
        if found and (found[0][2] or form.get("different") != "1"):
            raise BookError("This may be someone you already have. Choose below.")
        cid = con.execute("INSERT INTO customer (name, created_at) VALUES (?,?)", (name, db.now().isoformat())).lastrowid
    add_nickname(con, cid, form.get("nickname", ""))
    for k in CONTACTS:
        add_contact(con, cid, k, form.get(k, ""))
    add_address(con, cid, form.get("address", ""))
    return cid


def save_customer(con, cid, form):
    name = clean(form.get("name", ""))
    if not name:
        raise BookError("Enter the customer's name.")
    nickname = clean(form.get("nickname", customer(con, cid)["nickname"] or ""))  # a page opened before the upgrade has no such box
    con.execute("UPDATE customer SET name=?, nickname=?, notes=? WHERE id=?", (name, nickname or None, form.get("notes", "").strip() or None, cid))
    for kind, rows in contacts(con, cid).items():
        for r in rows:
            new = tidy(kind, form.get(f"k_{r['id']}", r["value"]))
            if new == r["value"]:
                continue
            if new and kind == "phone":
                phone_is_free(con, new, cid)
            con.execute("DELETE FROM customer_contact WHERE id=?", (r["id"],))
            if new and new.casefold() not in [x["value"].casefold() for x in contacts(con, cid)[kind]]:
                con.execute("INSERT INTO customer_contact (id, customer_id, kind, value) VALUES (?,?,?,?)", (r["id"], cid, kind, new))
        add_contact(con, cid, kind, form.get(kind, ""))
    for a in addresses(con, cid):
        text = form.get(f"a_{a['id']}", a["address"])
        if "\n".join(text.split()) != "\n".join(a["address"].split()):
            con.execute("UPDATE customer_address SET active=0 WHERE id=?", (a["id"],))  # orders keep their own copy
            add_address(con, cid, text)
    add_address(con, cid, form.get("address", ""))


def merge(con, keep, drop):
    """drop's orders, contacts and addresses move to keep. The old row stays, pointing at keep."""
    a, b = customer(con, keep), customer(con, drop)
    if not a or not b or keep == drop or a["merged_into"] or b["merged_into"]:
        raise BookError("Choose the other record for the same person.")
    con.execute('UPDATE "order" SET customer_id=? WHERE customer_id=?', (keep, drop))
    rows = con.execute("SELECT * FROM customer_contact WHERE customer_id=? ORDER BY id", (drop,)).fetchall()
    con.execute("DELETE FROM customer_contact WHERE customer_id=?", (drop,))
    for r in rows:
        add_contact(con, keep, r["kind"], r["value"])
    for r in addresses(con, drop):
        add_address(con, keep, r["address"])
    con.execute("UPDATE customer_address SET active=0 WHERE customer_id=?", (drop,))
    notes = "\n".join(x for x in (a["notes"], b["notes"], f"Also recorded as {b['name']}" if b["name"] != a["name"] else "") if x)
    con.execute("UPDATE customer SET notes=? WHERE id=?", (notes or None, keep))
    add_nickname(con, keep, b["nickname"])
    con.execute("UPDATE customer SET merged_into=? WHERE id=? OR merged_into=?", (keep, drop, drop))


# ---- which bake, and what fits ----

def lock_at(bake_date):
    """Thursday 18:00: flour is weighed after this, so orders stop changing the containers."""
    return datetime.combine(date.fromisoformat(str(bake_date)) - timedelta(days=2), time(18), BKK)


def locked(cyc):
    return db.now() >= lock_at(cyc["bake_date"])


def bake_day(delivery):
    """The Saturday on or before the delivery date."""
    return delivery - timedelta(days=(delivery.weekday() - 5) % 7)


def open_bakes(con):
    """Bakes an order can still join, soonest first."""
    return [c for c in con.execute("SELECT * FROM bake_cycle ORDER BY bake_date").fetchall() if not R.is_past(c)]


def new_bake_days(con, count=12):
    """The next Saturdays that have no bake yet and whose plan would still be open."""
    taken = {c["bake_date"] for c in con.execute("SELECT bake_date FROM bake_cycle")}
    d, out = bake_day(db.now().date()), []
    while len(out) < count:
        if str(d) not in taken and db.now() < lock_at(d):
            out.append(str(d))
        d += timedelta(days=7)
    return out


def check_bake(con, form, delivery):
    """The form names a bake and a delivery date. They must belong together."""
    if "bake" not in form:
        return
    if form["bake"] == "new":
        try:
            day = date.fromisoformat(form.get("new_bake", ""))
        except ValueError:
            day = None
        if not day or day.weekday() != 5:
            raise BookError("Choose the Saturday of the new bake.")
    else:
        c = R.cycle(con, int(form["bake"])) if form["bake"].isdecimal() else None
        if not c:
            raise BookError("Choose a bake, or create a new one.")
        day = date.fromisoformat(c["bake_date"])
    if bake_day(date.fromisoformat(delivery)) != day:
        raise BookError(f"Choose a delivery date from {d_text(day)} to {d_text(day + timedelta(days=6))} for this bake, or choose another bake.")


def suggest_delivery(con):
    for c in con.execute("SELECT * FROM bake_cycle ORDER BY bake_date"):
        if not locked(c):
            return c["bake_date"]
    d = R.suggest_date()
    while db.now() >= lock_at(d) or con.execute("SELECT 1 FROM bake_cycle WHERE bake_date=?", (str(d),)).fetchone():
        d += timedelta(days=7)
    return str(d)


def ordered(con, cid, but=0):
    """{style: loaves} in confirmed orders."""
    out = dict.fromkeys(STYLE_NAME, 0)
    for r in con.execute('SELECT l.style, SUM(l.qty) n FROM order_line l JOIN "order" o ON o.id=l.order_id '
                         "WHERE o.bake_cycle_id=? AND o.status='confirmed' AND o.id<>? GROUP BY l.style", (cid, but)):
        out[r["style"]] = r["n"]
    return out


def planned(con, cid):
    out = dict.fromkeys(STYLE_NAME, 0)
    for b in R.batches(con, cid):
        out[b["style"]] += b["loaves"]
    return out


def grow(slots, need):
    """Add loaves until every style in need is covered: first its own containers, then empty ones.

    slots: {container: [style, loaves]}. Returns (new slots, {style: loaves that have no container})."""
    slots, short = {n: list(v) for n, v in slots.items()}, {}
    for style, want in need.items():
        gap = want - sum(n for s, n in slots.values() if s == style)
        for no in sorted(slots):
            if gap > 0 and slots[no][0] == style:
                add = min(gap, CONTAINER_MAX - slots[no][1])
                slots[no][1] += add
                gap -= add
        for no in range(1, CONTAINERS + 1):
            if gap > 0 and no not in slots:
                slots[no] = [style, min(gap, CONTAINER_MAX)]
                gap -= slots[no][1]
        if gap > 0:
            short[style] = gap
    return slots, short


def shape(con, cid):
    return {b["batch_no"]: [b["style"], b["loaves"]] for b in R.batches(con, cid)}


def why_not(con, cyc, need, more):
    """None when the orders in need fit this bake, else the reason in words. Only styles in more are checked:
    a plan the user trimmed by hand must not block an unrelated order."""
    _, short = grow(shape(con, cyc["id"]), {s: n for s, n in need.items() if s in more})
    have = planned(con, cyc["id"])
    grows = {s: need[s] - have[s] for s in more if need[s] > have[s]}
    if short:
        total = sum(need.values())
        kinds = " and ".join(f"{n} {STYLE_NAME[s]}" for s, n in short.items())
        boxes = sum(-(-n // CONTAINER_MAX) for n in need.values())
        text = f"{NO_ROOM} the bake on {d_text(cyc['bake_date'])}: no container is left for {kinds}. "
        if total > CONTAINERS * CONTAINER_MAX:
            return text + f"Orders would come to {total} loaves; the most is {CONTAINERS * CONTAINER_MAX}."
        if boxes > CONTAINERS:
            return text + f"One container holds one loaf type, up to {CONTAINER_MAX}, so these orders need {boxes} containers and there are {CONTAINERS}."
        return text + "The plan uses containers for loaves nobody has ordered. Free one in the plan, then save this order again."
    if grows and locked(cyc):
        kinds = " and ".join(f"{n} {STYLE_NAME[s]}" for s, n in grows.items())
        return (f"{NO_ROOM} the bake on {d_text(cyc['bake_date'])}: its plan was locked on {lock_at(cyc['bake_date']):%a %H:%M} "
                f"and has no spare loaves ({kinds} short). Change the plan by hand first, or choose a later bake.")
    return None


def put(con, cyc, slots):
    """Write the containers without touching the mix start."""
    R.save_plan(con, cyc, cyc["mix_start"], {n: (s, str(k)) for n, (s, k) in sorted(slots.items()) if k}, by_orders=True)


def auto(con, cid):
    """{style: loaves in the plan that orders put there}. Only these are taken out again on a cancellation."""
    return {**dict.fromkeys(STYLE_NAME, 0),
            **{r["style"]: r["loaves"] for r in con.execute("SELECT * FROM plan_from_orders WHERE bake_cycle_id=?", (cid,))}}


def sync(con, cyc, before):
    """Bring the containers in line with the orders. before: ordered() as it was."""
    if locked(cyc) or R.is_past(cyc):
        return
    cid, now, mine = cyc["id"], ordered(con, cyc["id"]), auto(con, cyc["id"])
    had = planned(con, cid)
    old = shape(con, cid)
    slots = {n: list(v) for n, v in old.items()}
    for s in STYLE_NAME:  # take out first, so a freed container can hold another style
        cut = min(max(before[s] - now[s], 0), mine[s], max(had[s] - now[s], 0))
        mine[s] -= cut
        for no in sorted(slots, reverse=True):
            if slots[no][0] == s and cut:
                n = min(cut, slots[no][1])
                slots[no][1] -= n
                cut -= n
    slots, _ = grow({n: v for n, v in slots.items() if v[1]}, {s: n for s, n in now.items() if n > before[s]})
    after = dict.fromkeys(STYLE_NAME, 0)
    for s, n in slots.values():
        after[s] += n
    for s in STYLE_NAME:
        mine[s] += max(after[s] - had[s], 0)
    if slots != old:
        put(con, cyc, slots)
    con.execute("DELETE FROM plan_from_orders WHERE bake_cycle_id=?", (cid,))
    con.executemany("INSERT INTO plan_from_orders VALUES (?,?,?)", [(cid, s, n) for s, n in mine.items() if n])


def warnings(con, cyc):
    """What breaks or bends the batch rules in this bake, in words."""
    cid, out = cyc["id"], []
    want, have = ordered(con, cid), planned(con, cid)
    sale, total = sum(want.values()), sum(have.values())
    for s, n in want.items():
        if n > have[s]:
            out.append(f"{STYLE_NAME[s]}: {n} ordered but only {have[s]} in the plan.")
    if sale > IDEAL_SALE:
        out.append(f"{sale} loaves ordered. The ideal is {IDEAL_SALE} for sale.")
    if total > IDEAL_SALE + IDEAL_SELF:
        out.append(f"{total} loaves in the plan. The ideal is {IDEAL_SALE + IDEAL_SELF}: {IDEAL_SALE} for sale and {IDEAL_SELF} for yourself.")
    waiting = con.execute("SELECT COUNT(*) FROM \"order\" WHERE bake_cycle_id=? AND status='waiting'", (cid,)).fetchone()[0]
    if waiting:
        out.append(f"{waiting} {'order is' if waiting == 1 else 'orders are'} waiting: not in the plan because there was no room.")
    return out


# ---- orders ----

def order(con, oid):
    return con.execute('SELECT * FROM "order" WHERE id=?', (oid,)).fetchone()


def lines(con, oid):
    return {r["style"]: r["qty"] for r in con.execute("SELECT * FROM order_line WHERE order_id=?", (oid,))}


def loaf_prices(con):
    return {r["style"]: r["price"] for r in con.execute("SELECT * FROM loaf_price")}


def line_prices(con, oid):
    """{style: price of one loaf} as saved on the order."""
    return {r["style"]: r["price"] for r in con.execute("SELECT * FROM order_line WHERE order_id=?", (oid,))}


def fee_rule(con):
    return dict(con.execute("SELECT base, covers, extra FROM fee_rule").fetchone())


def usual_fee(con, how, loaves):
    """THB for this many loaves. Pick up is free; a bike fare is entered later (None); the rest use the rule."""
    if how in BIKES:
        return None
    r = fee_rule(con)
    return 0 if how == "pickup" else r["base"] + r["extra"] * max(0, loaves - r["covers"])


def save_prices(con, form):
    for s, n in STYLE_NAME.items():
        price = R.parse("", form.get(f"p_{s}", ""), "int", 1, 100000, n)
        if price is None:
            raise BookError(f"{n}: enter the price of one loaf.")
        con.execute("UPDATE loaf_price SET price=? WHERE style=?", (price, s))
    for k, (n, lo) in FEE_BOXES.items():
        value = R.parse("", form.get(k, ""), "int", lo, 100000, n)
        if value is None:
            raise BookError(f"{n}: enter a number.")
        con.execute(f"UPDATE fee_rule SET {k}=?", (value,))


def money(con, o):
    """(loaves, delivery fee, total) in THB. The fee is None while a bike fare is pending; the total then leaves it out."""
    goods = con.execute("SELECT COALESCE(SUM(qty * price), 0) FROM order_line WHERE order_id=?", (o["id"],)).fetchone()[0]
    return goods, o["delivery_fee"], goods + (o["delivery_fee"] or 0)


def loaves_text(items):
    return ", ".join(f"{items[s]} {n}" for s, n in STYLE_NAME.items() if items.get(s))


def read_order(con, cid, form, old=None):
    """Checked values from the order form."""
    if form.get("channel") not in CHANNELS:
        raise BookError("Choose where the order came from.")
    try:
        day = date.fromisoformat(form.get("delivery_date", ""))
    except ValueError:
        raise BookError("Choose the delivery date: the day the customer gets the bread.") from None
    items = {s: R.parse("", form.get(f"q_{s}", ""), "int", 0, 32, n) or 0 for s, n in STYLE_NAME.items()}
    items = {s: n for s, n in items.items() if n}
    if not items:
        raise BookError("Enter how many loaves of at least one type.")
    how = form.get("delivery_type")
    if how not in DELIVERY:
        raise BookError("Choose how the order is delivered.")
    address = None
    if how != "pickup":
        pick = form.get("address_id", "")
        if form.get("address", "").strip():
            address = add_address(con, cid, form["address"])
        elif pick == "keep" and old and old["address"]:
            address = old["address"]
        elif pick.isdigit():
            row = con.execute("SELECT address FROM customer_address WHERE id=? AND customer_id=?", (int(pick), cid)).fetchone()
            address = row and row["address"]
        if not address:
            raise BookError(f"{DELIVERY[how]}: choose or type the delivery address.")
    fee = 0
    if how != "pickup":
        fee = R.parse("", form.get("delivery_fee", ""), "int", 0, 100000, "Delivery fee")
        fee = usual_fee(con, how, sum(items.values())) if fee is None else fee
    return {"delivery_fee": fee, "channel": form["channel"], "delivery_date": str(day), "delivery_type": how, "address": address,
            "tracking": (clean(form.get("tracking", "")) or None) if how in BIKES + CARRIERS else None,
            "notes": form.get("notes", "").strip() or None}, items


def cycle_for(con, delivery):
    """The bake for this delivery date, added if there is none yet."""
    day = bake_day(date.fromisoformat(delivery))
    if db.now().date() > day + timedelta(days=1):
        raise BookError(f"The bake for {d_text(delivery)} was on {d_text(day)} and is over. Choose a later delivery date.")
    c = con.execute("SELECT * FROM bake_cycle WHERE bake_date=?", (str(day),)).fetchone()
    return c or R.cycle(con, R.add_cycle(con, str(day)))


def save_order(con, cid, form, oid=None):
    """Returns the order id. When it breaks the batch rule nothing is saved, unless form['wait'] is set."""
    from . import packing  # it needs this module too
    old = order(con, oid) if oid else None
    token = form.get("token", "")
    if not old and token:
        twin = con.execute('SELECT id FROM "order" WHERE token=?', (token,)).fetchone()
        if twin:
            return twin["id"]  # the button was pressed twice
    values, items = read_order(con, cid, form, old)
    from_cyc = R.cycle(con, old["bake_cycle_id"]) if old else None
    if old and R.is_past(from_cyc):
        if values["delivery_date"] != old["delivery_date"] or items != lines(con, oid):
            raise BookError("This bake is over, so the delivery date and loaves can no longer change.")
        con.execute('UPDATE "order" SET channel=:channel, delivery_type=:delivery_type, address=:address, tracking=:tracking, notes=:notes, '
                    "delivery_fee=:delivery_fee, updated_at=:now WHERE id=:id", {**values, "now": db.now().isoformat(), "id": oid})
        if any(values[k] != old[k] for k in ("delivery_type", "address")):
            packing.order_changed(con, oid)
        return oid
    check_bake(con, form, values["delivery_date"])
    cyc = cycle_for(con, values["delivery_date"])
    was = lines(con, oid) if old else {}
    befores = {c["id"]: (c, ordered(con, c["id"])) for c in (from_cyc, cyc) if c}
    need = ordered(con, cyc["id"], but=oid or 0)
    for s, n in items.items():
        need[s] += n
    held = lines(con, oid) if old and old["status"] == "confirmed" and old["bake_cycle_id"] == cyc["id"] else {}
    more = [s for s, n in items.items() if n > held.get(s, 0)]
    reason = fits_after(con, cyc, befores, oid, need, more) if old else why_not(con, cyc, need, more)
    if reason and form.get("wait") != "1":
        raise BookError(reason)
    row = {**values, "customer_id": cid, "bake_cycle_id": cyc["id"], "status": "waiting" if reason else "confirmed",
           "now": db.now().isoformat(), "token": token or secrets.token_hex(8), "id": oid}
    price = {**loaf_prices(con), **(line_prices(con, oid) if old else {})}  # loaves already on the order keep their price
    if old:
        con.execute('UPDATE "order" SET delivery_fee=:delivery_fee, bake_cycle_id=:bake_cycle_id, channel=:channel, delivery_date=:delivery_date, delivery_type=:delivery_type, '
                    "address=:address, tracking=:tracking, notes=:notes, status=:status, updated_at=:now WHERE id=:id", row)
        con.execute("DELETE FROM order_line WHERE order_id=?", (oid,))
    else:
        oid = con.execute('INSERT INTO "order" (delivery_fee, customer_id, bake_cycle_id, channel, delivery_date, delivery_type, address, tracking, notes, status, '
                          "token, created_at, updated_at) VALUES (:delivery_fee, :customer_id, :bake_cycle_id, :channel, :delivery_date, :delivery_type, "
                          ":address, :tracking, :notes, :status, :token, :now, :now)", row).lastrowid
    con.executemany("INSERT INTO order_line (order_id, style, qty, price) VALUES (?,?,?,?)", [(oid, s, n, price[s]) for s, n in items.items()])
    if old and (items != was or any(values[k] != old[k] for k in ("delivery_date", "delivery_type", "address"))):
        packing.order_changed(con, oid)
    for c, before in befores.values():
        sync(con, R.cycle(con, c["id"]), before)
    return oid


def fits_after(con, cyc, befores, oid, need, more):
    """why_not() for a changed order: its own old loaves are taken out of the plan first."""
    con.execute("SAVEPOINT try_out")
    try:
        con.execute("UPDATE \"order\" SET status='cancelled' WHERE id=?", (oid,))
        sync(con, cyc, befores[cyc["id"]][1])
        return why_not(con, cyc, need, more)
    finally:
        con.execute("ROLLBACK TO try_out")
        con.execute("RELEASE try_out")


def cancel(con, oid):
    o = order(con, oid)
    c = R.cycle(con, o["bake_cycle_id"])
    before = ordered(con, c["id"])
    con.execute("UPDATE \"order\" SET status='cancelled', updated_at=? WHERE id=?", (db.now().isoformat(), oid))
    sync(con, c, before)


def has_room(con, o):
    c = R.cycle(con, o["bake_cycle_id"])
    need = ordered(con, c["id"])
    items = lines(con, o["id"])
    for s, n in items.items():
        need[s] += n
    return not R.is_past(c) and why_not(con, c, need, items) is None
