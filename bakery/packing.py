"""Packing and handing over the orders of a bake, and the shop address for the labels."""
from . import db, orders as O
from .db import BookError

# What "handed over" is called for each way of delivery.
SENT = {"pickup": "Picked up", "dropoff": "Delivered", **{k: "Given to rider" for k in O.BIKES}, **{k: "Sent" for k in O.CARRIERS}}


def rows(con, cid):
    """Confirmed orders of a bake with their packing ticks, by delivery date."""
    return con.execute("SELECT o.*, p.packed_at, p.sent_at, COALESCE(p.recheck, 0) AS recheck FROM \"order\" o "
                       "LEFT JOIN packing p ON p.order_id = o.id WHERE o.bake_cycle_id=? AND o.status='confirmed' "
                       "ORDER BY o.delivery_date, o.id", (cid,)).fetchall()


def save(con, cid, oid, what, value):
    """One tick or the tracking text. what: packed, sent or tracking."""
    o = next((r for r in rows(con, cid) if r["id"] == oid), None)
    if not o:
        raise BookError("This order is no longer confirmed for this bake. Reload the page.")
    if what == "tracking":
        if o["delivery_type"] not in O.BIKES + O.CARRIERS:
            raise BookError("This order has no tracking number.")
        con.execute('UPDATE "order" SET tracking=?, updated_at=? WHERE id=?', (O.clean(value) or None, db.now().isoformat(), oid))
        return
    if what not in ("packed", "sent"):
        raise BookError("Reload the page and try again.")
    on, now = value == "1", db.now().isoformat()
    packed, sent = o["packed_at"], o["sent_at"]
    if what == "sent":
        sent = (sent or now) if on else None
        packed = packed or sent  # it cannot leave without being packed
    elif not on and sent:
        raise BookError(f"Untick {SENT[o['delivery_type']]} first.")
    else:
        packed = (packed or now) if on else None
    con.execute("INSERT OR REPLACE INTO packing (order_id, packed_at, sent_at, recheck) VALUES (?,?,?,?)",
                (oid, packed, sent, 0 if packed else o["recheck"]))


def order_changed(con, oid):
    """Loaves, date, method or address changed: a packed box that is still here must be checked again."""
    con.execute("UPDATE packing SET packed_at=NULL, recheck=1 WHERE order_id=? AND packed_at IS NOT NULL AND sent_at IS NULL", (oid,))


def shop(con):
    return con.execute("SELECT * FROM shop").fetchone()


def save_shop(con, form):
    name, address = O.clean(form.get("name", "")), form.get("address", "").replace("\r\n", "\n").strip()
    if not name or not address:
        raise BookError("Enter the shop name and address.")
    con.execute("INSERT OR REPLACE INTO shop (id, name, phone, address) VALUES (1,?,?,?)", (name, O.phone(form.get("phone", "")) or None, address))
