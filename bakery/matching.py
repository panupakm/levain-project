"""Which messages of a chat belong to which order (R11). Rules only: no message text leaves the app, and no order is created or changed.

A message keeps its place in "to": an order's token, ASK, NOT, or nothing. Tokens are never used twice, while an order
number can come back after an older copy of the book is restored or a bake is deleted."""
import re
from datetime import date, timedelta

from . import db, orders as O

ASK, NOT = "?", "x"

# Three details the owner has not confirmed (2027-01-02). Each is decided here and nowhere else.
OPEN_DAYS = 3             # an order collects messages until this many days after its delivery date
ONE_ORDER_TAKES_ALL = True  # with one open order, every message that does not look like a new order goes to it
CANCELLED_ASKS = False    # True: the messages of a cancelled order ask "Which order?" again

ORDER_QUESTION = ("สั่งซาวโดว์", "Order sourdough")
LOAF = r"(?:country|cranberr(?:y|ies)|multi[\s-]?grain|cheese|คันทรี|แครนเบอ|มัลติ\s?เกรน|ชีส)"
WORDS = r"two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|หนึ่ง|สอง|สาม|สี่|ห้า|หก|เจ็ด|แปด|เก้า|สิบ"
NUMBER = re.compile(rf"\d|\b(?:{WORDS})\b|(?:หนึ่ง|สอง|สาม|สี่|ห้า|หก|เจ็ด|แปด|เก้า|สิบ)|\bone\s+(?:more\s+|extra\s+|mixed\s+)?(?:loaf|{LOAF})", re.I)


def plain(text):
    return " ".join(text.split()).casefold()


QUESTIONS = {plain(q) for q in (*ORDER_QUESTION, " · ".join(ORDER_QUESTION))}


def looks_like_order(m):
    """Only a label. A number with # is an order's number, not a number of loaves."""
    if m["me"]:
        return False
    text = re.sub(r"#\s*\d+", " ", m["text"])
    return plain(m["text"]) in QUESTIONS or bool(re.search(LOAF, text, re.I) and NUMBER.search(text))


def of_chat(con, chat_id):
    """Orders saved from this chat that still belong to its customer and are not cancelled, oldest first."""
    who = con.execute("SELECT customer_id FROM fb_chat WHERE chat_id=?", (chat_id,)).fetchone()
    if not who or not who[0]:
        return []
    rows = con.execute('SELECT o.* FROM "order" o JOIN fb_chat_order l ON l.order_id=o.id WHERE l.chat_id=? ORDER BY o.id', (chat_id,)).fetchall()
    mine = person(con, who[0])
    return [o for o in rows if o["status"] != "cancelled" and person(con, o["customer_id"]) == mine]


def person(con, cid):
    """Two records of one person may have been combined."""
    c = O.customer(con, cid)
    while c and c["merged_into"]:
        c = O.customer(con, c["merged_into"])
    return c and c["id"]


def is_open(o):
    return db.now().date() <= date.fromisoformat(o["delivery_date"]) + timedelta(days=OPEN_DAYS)


def decide(m, msgs, opened):
    """Where a customer's message goes. opened: {token: number} of the chat's open orders."""
    if not opened:
        return None
    answered = next((x.get("to") for x in msgs if m.get("re") and x["id"] == m["re"]), None)
    if answered in opened:
        return answered
    named = {int(n) for n in re.findall(r"#\s*(\d{1,9})", m["text"])} & set(opened.values())
    if len(named) == 1:
        return next(t for t, n in opened.items() if n in named)
    if len(opened) == 1 and ONE_ORDER_TAKES_ALL and not looks_like_order(m):
        return next(iter(opened))
    return ASK


def match(msgs, fresh, opened):
    """Places the new messages. msgs: the whole chat in time order; only those whose id is in fresh are touched."""
    last = None
    for m in msgs:
        if m.get("auto"):
            continue
        if m["id"] in fresh:
            m["to"] = last if m["me"] else decide(m, msgs, opened)
        last = m.get("to")


def saved(msgs, token, chosen=None):
    """A new order takes the chosen messages, or every message that has no order and was not set aside."""
    for m in msgs:
        if not m.get("auto") and (m["id"] in chosen if chosen else m.get("to") in (None, ASK)):
            m["to"] = token


def heading(m, orders, opened):
    """What a message shows: an order's token, ASK, NOT, or "" for one whose order is cancelled or no longer this chat's."""
    to = m.get("to")
    if to in orders:
        return to
    if to == ASK:
        return ASK if opened else NOT
    if to in (None, NOT):
        return NOT
    return ASK if CANCELLED_ASKS and opened else ""


def groups(msgs, orders, opened):
    """[(heading, messages)]: neighbours with the same place. An automatic answer joins the group it stands in."""
    out = []
    for m in msgs:
        h = heading(m, orders, opened)
        if out and (m.get("auto") or out[-1][0] in (h, None)):
            out[-1][1].append(m)
            if out[-1][0] is None and not m.get("auto"):
                out[-1] = (h, out[-1][1])
        else:
            out.append((None if m.get("auto") else h, [m]))
    return [(NOT if h is None else h, ms) for h, ms in out]


def state(c, opened):
    """For the list of chats: "ask", "looks" or nothing."""
    if opened and any(m.get("to") == ASK for m in c["msgs"]):
        return "ask"
    return "looks" if any(m.get("to") is None and looks_like_order(m) for m in c["msgs"]) else ""


def adopt(c, orders):
    """A chat from before version 2.17: its order takes what was written before it was saved, the rules place the rest."""
    from .facebook import when_iso
    if orders and not any("to" in m for m in c["msgs"]):
        first = orders[0]
        born = when_iso(first["created_at"])
        for m in c["msgs"]:
            if m["t"] <= born:
                m["to"] = first["token"]
        match(c["msgs"], {m["id"] for m in c["msgs"] if m["t"] > born}, {o["token"]: o["id"] for o in orders if is_open(o)})
