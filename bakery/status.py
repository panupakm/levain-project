"""Where a bake cycle is. Worked out from the ticks and dates, so it cannot drift from what was done."""
from datetime import date

from . import db, packing as K, prep as P, records as R
from .db import BookError

NAMES = {"not_started": "Not started", "preparation": "Preparation", "dough": "Dough mixing", "baking": "Baking",
         "delivery": "Delivery", "completed": "Completed"}
ORDER = list(NAMES)


def automatic(con, cyc):
    """The furthest stage with something ticked. Delivery: the last load is out or an order has left. Completed: every
    order is handed over. Without any packing ticks it goes by date: the bake is over and the last delivery date has passed."""
    orders = K.rows(con, cyc["id"])
    gone = sum(bool(o["sent_at"]) for o in orders)
    if orders and gone == len(orders):
        return "completed"
    if gone or R.is_past(cyc) and any(o["packed_at"] for o in orders):
        return "delivery"
    if R.is_past(cyc):
        last = con.execute("SELECT MAX(delivery_date) FROM \"order\" WHERE bake_cycle_id=? AND status='confirmed'", (cyc["id"],)).fetchone()[0]
        return "delivery" if last and date.fromisoformat(last) >= db.now().date() else "completed"
    tasks = P.tasks(con, cyc)
    done = {d: n for d, (n, _) in P.progress(P.weights(con, cyc), tasks).items()}
    bake = tasks["bake"]["after"]
    if len(bake) > 1 and bake[-1]["done"]:
        return "delivery"
    return "baking" if done["bake"] else "dough" if done["dough"] else "preparation" if done["prep"] else "not_started"


def now(con, cyc):
    """(stage, stage worked out automatically). A stage set by hand counts only while it is ahead of the ticks."""
    auto, hand = automatic(con, cyc), cyc["status_by_hand"]
    return (hand if hand and ORDER.index(hand) > ORDER.index(auto) else auto), auto


def set_by_hand(con, cyc, stage):
    if stage and stage not in NAMES:
        raise BookError("Choose a status.")
    if stage and ORDER.index(stage) <= ORDER.index(automatic(con, cyc)):
        stage = ""  # the ticks are already there
    con.execute("UPDATE bake_cycle SET status_by_hand=? WHERE id=?", (stage or None, cyc["id"]))
