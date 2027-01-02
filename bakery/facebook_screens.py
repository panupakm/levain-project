"""Screens for Facebook chats: setup, the chats, and an order next to a chat, and replying. Wording follows the design, revision 5 and R11."""
import json
import secrets
from datetime import date, datetime, timedelta

from . import db, facebook as F, matching as M, order_screens as Z, orders as O, questions as A, records as R
from .db import BookError, STYLE_NAME
from .questions import DAY_TH, INBOX, LOAF_TH, MONTH_TH
from .screens import FB, NotAllowed, NotFound, e, page

META = "https://developers.facebook.com/apps"
RULE = "https://www.facebook.com/business/help/1095661473946872"
STEPS = ("Before you start", "Create the Meta app", "Connect your Page", "Test with a real message", "Choose chats and finish")
CHATS, MORE, HOME = ("Chats", "/chats"), ("More", "/more"), ("Facebook Page", "/facebook")
PERMISSIONS = "pages_messaging\npages_manage_metadata\npages_read_engagement\npages_show_list\nbusiness_management"
TICKS = {"name": ("App name", "Meta does not allow “Facebook” or “FB” in it"), "mail": ("Contact email", "One you read: Meta writes to it"),
         "priv": ("Privacy policy address", "A public web page"), "terms": ("Terms of service address", "A public web page"),
         "icon": ("App icon", "Your own picture, without any Meta logo"), "cat": ("Category", "Choose the closest one"),
         "why": ("App purpose", "For example: my own shop reads and answers its Page's messages to take orders")}

# About automatic deletion (design revision 5, waiting for the owner's OK).
RULE_90 = f"{F.KEEP_DAYS} days after you mark a chat done, its messages are deleted from this app."
STILL_90 = f"Done chats are still deleted {F.KEEP_DAYS} days after you marked them done."

# Customer-facing wording, confirmed by the owner 2027-01-01. Change it only with his approval.
ASK = {"en": "To order, please copy this and fill it in:\n\nName:\nPhone number:\nLoaves (type and number):\nDelivery date:\nPick up or delivery:\nAddress, if delivery:",
       "th": "สั่งขนมปัง กรุณาคัดลอกแล้วกรอกข้อมูลค่ะ\n\nชื่อ:\nเบอร์โทร:\nขนมปัง (ชนิดและจำนวน):\nวันที่ต้องการรับ:\nรับเองหรือจัดส่ง:\nที่อยู่ (ถ้าจัดส่ง):"}
SEND_TH = {"dropoff": "ส่งตามที่อยู่", "other": "ขนส่งอื่น"}


def long(d):
    d = date.fromisoformat(d) if isinstance(d, str) else d
    return f"{d:%A} {d.day} {d:%B}"


def short(d):
    return F.day(int(datetime.fromisoformat(d + "T12:00:00+07:00").timestamp()))


def summary(con, o, lang):
    f = date.fromisoformat(o["delivery_date"])
    goods, fee, total = O.money(con, o)
    how, pick, wait = o["delivery_type"], o["delivery_type"] == "pickup", o["status"] == "waiting"
    items, name = O.lines(con, o["id"]), O.DELIVERY[how]
    loaves = "\n".join(f"{n if lang == 'en' else LOAF_TH[s]} x {items[s]}" for s, n in STYLE_NAME.items() if items.get(s))
    if lang == "en":
        top = "Thank you. This bake is full, so your order is on our waiting list. We will message you if there is room." if wait else "Thank you. Here is your order:"
        send = name.replace("Bike: ", "Delivery by ").replace(" at home", "") + ("" if pick else f"\nAddress: {o['address']}")
        cost = "" if pick else f"Delivery: {'we will tell you the fee later' if fee is None else f'{fee} THB'}\n"
        return (f"{top}\n\nOrder #{o['id']}\n{loaves}\nDate: {long(f)}\n{send}\n\nLoaves: {goods} THB\n{cost}Total: {total} THB{' plus delivery' if fee is None else ''}"
                + ("" if wait else "\n\nPlease tell us if anything is wrong."))
    top = "ขอบคุณค่ะ รอบนี้เต็มแล้ว เราใส่ชื่อไว้ในรายการรอ และจะแจ้งหากมีที่ว่างค่ะ" if wait else "ขอบคุณค่ะ สรุปรายการสั่งซื้อ:"
    send = "รับเอง" if pick else f"จัดส่ง: {SEND_TH.get(how, name.replace('Bike: ', ''))}\nที่อยู่: {o['address']}"
    cost = "" if pick else f"ค่าส่ง: {'จะแจ้งให้ทราบภายหลัง' if fee is None else f'{fee} บาท'}\n"
    return (f"{top}\n\nออเดอร์ #{o['id']}\n{loaves}\nวันที่: {DAY_TH[f.weekday()]} {f.day} {MONTH_TH[f.month - 1]}\n{send}\n\nค่าขนมปัง: {goods} บาท\n{cost}รวม: {total} บาท{' ไม่รวมค่าส่ง' if fee is None else ''}"
            + ("" if wait else "\n\nหากมีข้อมูลผิด กรุณาแจ้งเราได้เลยค่ะ"))


def at_meta(before):
    """How to cancel the key at Facebook (K6, approved 2027-01-02). Before deleting there is a third step: afterwards Levain has no key to check."""
    last = "<li>Come back here and press Check key, to see if Facebook still accepts it. After you delete the key, Levain cannot check it.</li>" if before else ""
    return ("<p><strong>To cancel the key, remove the app you made at Meta</strong></p>"
            "<p>Do this only if you need to, for example if someone else may have the key. Meta says it cancels every key made with the app. We have not tested it.</p>"
            "<p><strong>Careful:</strong> this stops every Page connected through that app, and you cannot undo it yourself. To connect a Page again, you make a new app at Meta.</p>"
            '<ol><li><a href="https://developers.facebook.com/apps" target="_blank" rel="noopener noreferrer">Open your apps at Meta</a>.</li>'
            "<li>Beside your Levain app, press the three dots, then <strong>Remove App</strong>. Do not choose Archive App: it does not cancel keys.</li>"
            f"{last}</ol>")


# ---- small parts ----

def warn(title, text="", more=""):
    return f'<div class="flag" role="alert"><strong>{title}</strong>{f"<p>{text}</p>" if text else ""}{more}</div>'


def refused(err):
    """A refusal is a title, or a title and a line of help below it."""
    title, _, text = (err or "").partition("\n")
    return warn(e(title), e(text)) if err else ""


def note(text):
    return f'<div class="note" role="status">{text}</div>'


def act(do, label, cls="", at="", chat=""):
    """A button that is a form of its own. at: another address to send it to."""
    where = f' action="{at}"' if at else ""
    extra = f'<input type="hidden" name="chat" value="{e(chat)}">' if chat else ""
    style = f' class="{cls}"' if cls else ""
    return f'<form class="one" method="post"{where}>{extra}<button name="do" value="{do}"{style}>{label}</button></form>'


def go(href, label, cls="button"):
    return f'<a class="{cls}" href="{href}">{label}</a>'


def out(href, label):
    return f'<a class="button quiet" href="{href}" target="_blank" rel="noopener">{label} ↗<span class="sr"> (opens in a new tab)</span></a>'


def acts(*parts):
    return f'<div class="acts">{"".join(parts)}</div>'


def copy(box, label, cls="quiet"):
    return f'<button type="button" class="{cls}" data-copy="{box}">{label}</button>'


def languages(at, label):
    buttons = "".join(f'<button name="lang" value="{k}"{" aria-current=true" if k == at else ""}{" lang=th" if k == "th" else ""}>{t}</button>' for k, t in (("en", "English"), ("th", "ไทย")))
    return f'<form method="post" class="seg" role="group" aria-label="{label}"><input type="hidden" name="do" value="lang">{buttons}</form>'


def template(app):
    lang = app.fb.state["tlang"]
    return (f'{languages(lang, "Order form language")}<div class="field"><label for="tt">Order form text</label><textarea id="tt" class="tall" lang="{lang}">{e(ASK[lang])}</textarea></div>'
            + acts(copy("tt", "Copy order form")))


def steer(app):
    """Said once, on the page that follows an action."""
    if not app.fb.flash:
        return ""
    (text, chat, *more), app.fb.flash = app.fb.flash, None
    return note(f"<p>{e(text)}{''.join(more)}</p>{act('undo', 'Undo', 'quiet', '/chats', chat) if chat else ''}")


def watch(app, reload=False):
    """app.js asks now and then whether something new has to be shown."""
    return f'<div id="watch" hidden data-v="{app.fb.v}"{" data-reload=1" if reload else ""}{" data-busy=1" if app.fb.busy() else ""}></div>'


def need_computer(app):
    """The one check for the key, setup steps 3 to 5, disconnecting, stopping, deleting and the phones switch.

    web.py decides app.local: with --manage-from-any-device every device that can open the app counts."""
    if not app.local:
        raise NotAllowed("You can do this only on the computer running the app.")


def host(app):
    """Where the key and the chats are kept."""
    return "your private server" if app.anywhere else "this computer"


def may_read(app):
    return app.local or app.anywhere or app.fb.state["lan"]


def need_chats(app):
    if not may_read(app):
        raise NotAllowed("Chats are turned off on phones. You can read them on the computer running the app.")


def set_menu(app, con):
    """What every page's menu says about Facebook."""
    s, moved = app.fb.state, app.fb.moved(con)
    if moved or (s["ready"] and s["trouble"] in F.REFUSED):
        text = "Needs attention"
    elif s["ready"]:
        text = f"Connected to {s['page']['name']}"
    else:
        text = f"Setup: step {place(s)} of 5" if s["started"] else ""
    FB.update(news=app.fb.news() if may_read(app) else 0, tab=s["ready"] or moved or bool(app.fb.chats), note=text)


def place(s):
    return min(s["past"] + 1, 5)


def computer_card(text):
    return f'<div class="card"><h2>Continue on the computer</h2><p>{text}</p><p>There, open More, then Facebook Page. Your place is kept.</p></div>'


# ---- connection ----

def moment(t):
    return f"{F.clock(t)} today" if F.local(t).date() == db.now().date() else F.stamp(t, True)


def at(t):
    return f"at {moment(t)}" if F.local(t).date() == db.now().date() else f"on {F.day(t)} at {F.clock(t)}"


def slow_note(text):
    return note(f"<p><strong>Facebook asked us to slow down</strong></p><p>{text}</p>")


def connection(app, con, full=False):
    """full: also says when all is well."""
    fb, s = app.fb, app.fb.state
    last = f"Last checked {F.stamp(s['last_ok'], True)}." if s["last_ok"] else ""
    again = '<p role="status">Checking…</p>' if fb.busy() else act("check", "Check again", "quiet", "/chats")
    connect = f"<p>{go('/facebook/setup/3', 'Connect again')}</p>"
    if fb.moved(con):
        return warn("Connect your Page again", "Backups do not include the Facebook key or messages. Your orders and customers are here. After you connect, you choose which chats to bring in again.", connect)
    if not s["ready"]:
        return warn("Your Page is not connected", "These are the chats you kept. New messages are not coming in.", connect)
    if fb.slow():
        return slow_note(f"New messages will be late, not lost. The app tries again by itself at about {F.clock(s['slow_until'])}. There is nothing you need to do. {last}")
    if s["trouble"] in F.REFUSED:
        asked = f"Last checked {moment(s['checked']['at'])}." if s["checked"] else ""
        more = connect if app.local else "<p>To connect again, use the computer running Levain.</p>"
        if s["trouble"] == "perm":
            return warn("Facebook refused permission", f"New messages are not coming in. The key may still be valid, but it cannot read your Page's messages. {asked}", more)
        return warn("Facebook rejected the key", f"New messages are not coming in. This can happen after a password or Page access change. {asked}", more)
    if s["trouble"] == "offline":
        return warn("No internet", f"New messages will appear when it is back. {last} Chats already here, and saving orders, still work.", again)
    if s["trouble"] == "fb":
        return warn("Facebook is not responding", f"The app keeps trying. {last} You can still read the chats already here and save orders.", again)
    if not full:
        return ""
    if s["restored"] is not None:
        since = f" from {short(s['restored'])}" if s["restored"] else ""
        return note(f"<p><strong>You restored the book{since}</strong></p><p>Your chats did not change. Orders, and links between chats and customers, that you made after that day are not in this book. "
                    f"You may need to choose the customer again.</p>{act('restored', 'OK', 'quiet', '/chats')}")
    always = "" if app.anywhere else " while the app is running"
    button = "" if fb.busy() else act("check", "Check now", "quiet", "/chats")
    if fb.busy():
        text = "Checking…"
    elif fb.last_press and F.now() - fb.last_press < 120 and s["last_ok"] >= fb.last_press:
        text = "Checked just now." + ("" if fb.brought else " No new messages.")
    else:
        text = f"Checked at {F.stamp(s['last_ok'], True)}." if s["last_ok"] else ""
    return f'<div class="acts"><span class="dim" role="status">{text} Checks every 5 minutes{always}.</span>{button}</div>'


def orders_card(app, con):
    """On Orders: an invitation, where setup stands, or a broken connection."""
    fb, s = app.fb, app.fb.state
    told = steer(app) + A.reminder(app, con)
    if fb.moved(con) or (s["ready"] and s["trouble"] in F.REFUSED):
        return told + connection(app, con)
    if s["ready"]:
        return told
    if s["started"]:
        n = place(s)
        text = {"applied": "Waiting for Meta. Test again when they have replied.", "page": "Next: a public web page that Meta can open.", "gate": "Next: decide whether to ask Meta for approval.",
                "pub": "Next: publish the Meta app."}.get(s["t"], f"Next: {STEPS[n - 1]}.")
        return f'{told}<div class="card"><h2>Facebook setup: step {n} of 5</h2><p>{text} You can keep adding orders by hand.</p>{acts(go(f"/facebook/setup/{n}", "Continue setup"))}</div>'
    if s["hide"]:
        return told
    return (f"{told}<div class=\"card\"><h2>Get orders from your Facebook Page</h2><p>See your Page's messages here and turn them into orders. You still check and save every order.</p>"
            + acts(go("/facebook/setup/1", "Set it up", "button quiet"), act("hide", "Not now", "quiet", "/facebook")) + "</div>")


# ---- More > Facebook Page ----

KEY_IS = "<h2>Facebook key</h2><p>Levain uses this key to get your Page's messages and send your replies. The key itself is never shown.</p>"
ONLY_HERE = '<p class="dim">This is only for this copy of Levain. Another copy has its own key, and shows it there.</p>'


def same_place(app):
    """Where backups may still hold the key."""
    return "the server" if app.anywhere else "this computer"


def key_names(app):
    """The Page's name and the date the key was added, or that they are not known. Never the key or an id."""
    s, known = app.fb.state, app.fb.key_state() != "orphan"
    d = F.local(s["added"]) if known and s["added"] else None
    return e(s["page"]["name"]) if known else "Page unknown", f"Added {d.day} {d:%B} {d.year}" if d else "Date not recorded"


def key_status(app):
    fb, c = app.fb, app.fb.state["checked"]
    if fb.probe:
        return '<p role="status">Checking…</p>'
    if fb.slow():
        return tell("Could not check: Facebook asked us to slow down", f"Levain tries again at about {F.clock(fb.state['slow_until'])}. This does not mean the key stopped working.")
    if not c:
        return "<p><strong>Not checked yet</strong></p>"
    if c["kind"] == "ok":
        return f'<p class="ok"><strong>Working</strong></p><p class="dim">Facebook accepted it {at(c["at"])}.</p>'
    if c["kind"] == "rejected":
        return warn("Facebook rejected this key", f"Levain cannot get messages or send replies. This can happen after a password or Page access change, or after the app is removed at Meta. Checked {at(c['at'])}.")
    if c["kind"] == "perm":
        return warn("Facebook refused permission", f"The key may still be valid, but it cannot read your Page's messages. Connect again, and agree to everything Facebook asks about messages. Checked {at(c['at'])}.")
    title = {"offline": "Could not check: no internet", "slow": "Could not check: Facebook asked us to slow down"}.get(c["kind"], "Could not check: Facebook is not responding")
    return tell(title, "This does not mean the key stopped working." + (f" Facebook last accepted it {at(c['ok'])}." if c["ok"] else ""))


def tell(title, text):
    return f'<div class="note"><p><strong>{title}</strong></p><p>{text}</p></div>'


def check_button(label="Check key"):
    """A form of its own that app.js sends without leaving the page, so that nothing chosen on it is lost."""
    return f'<form class="one" method="post" action="/facebook" data-check><button name="do" value="checkkey" class="quiet">{label}</button></form>'


def key_entry(app):
    fb, s, state = app.fb, app.fb.state, app.fb.key_state()
    name, added = key_names(app)
    bad = s["checked"] and s["checked"]["kind"] in ("rejected", "perm") and not fb.probe and not fb.slow()
    setup, lost = state == "setup", state == "orphan"
    body = "<p>Levain found this key, but not its details. It is not using it. Delete it, then start setup again.</p>" if lost else ""
    body += f'<div class="fbstate">{key_status(app)}</div>'
    if setup:
        body += f"<p>Setup is at step {place(s)} of 5: {STEPS[place(s) - 1]}.</p>"
    again = "/facebook/setup/3" + ("?edit=1" if setup else "")
    if app.local:
        body += acts(go(f"/facebook/setup/{place(s)}", "Continue setup") if setup and not bad else "",
                     go(again, "Connect again") if bad and not lost else "",
                     check_button() if fb.checkable() and not fb.probe and not fb.slow() else "",
                     go(again, "Connect again", "button quiet") if state == "on" and not bad else "",
                     go("/facebook/delete", "Delete key", "button quiet"))
    else:
        body += '<p class="dim">To check or delete this key, use the computer running Levain.</p>'
    return f'<div class="card fbkey"><h3>{name}</h3><p class="meta">{added}</p>{body}</div>'


def no_key(app, con):
    fb, s = app.fb, app.fb.state
    kept = "<p>New messages are not coming in. The chats you kept are still under Orders, then Chats.</p>" if fb.chats else ""
    if fb.moved(con):
        buttons = ""  # the note above has the button
    elif not app.local:
        buttons = '<p class="dim">To connect your Page, use the computer running Levain.</p>'
    elif s["cut"] or not s["started"]:
        buttons = acts(go(f"/facebook/setup/{place(s) if s['started'] else 1}", "Connect again" if s["cut"] or fb.chats else "Start setup"),
                       go("/facebook/stop", "Stop setup", "button quiet") if s["started"] else "")
    else:
        n = place(s)
        kept += f"<p>Setup is at step {n} of 5: {STEPS[n - 1]}.</p>"
        buttons = acts(go(f"/facebook/setup/{n}", "Continue setup"), go("/facebook/stop", "Stop setup", "button quiet"))
    return f'<div class="card fbkey"><h3>No key saved</h3><p class="meta">This copy of Levain has no Facebook key.</p>{kept}{buttons}</div>'


def deleted_note(app):
    """After deleting. Kept until OK is pressed, so that loading the page again does not lose it."""
    g = app.fb.state["gone"]
    if not g or not app.local:
        return ""
    chats = {"kept": "Your chats are kept to read. ", "deleted": "Your chats were deleted from this copy too. "}.get(g["chats"], "")
    after = (f"<p>Facebook rejected this key {at(g['rejected'])}, before you deleted it.</p>" if g["rejected"]
             else f"<p>It may still work at Facebook. Other copies of Levain, or backups of {same_place(app)}, may still have it.</p>{at_meta(False)}")
    unsure = warn("We do not know if your last reply was sent",
                  f"Levain was sending a reply to {e(' and '.join(g['unsure']))} when you deleted the key. Look in Messenger before you send it again.") if g["unsure"] else ""
    return (f'<div class="note" role="status"><p><strong>Key deleted from this copy of Levain</strong></p><p>{chats}Orders and customers stay.</p>'
            f'{after}<p>{act("seen", "OK", "quiet")}</p></div>{unsure}')


def settings_page(app, con, args, form, err):
    fb, s, state = app.fb, app.fb.state, app.fb.key_state()
    moved = fb.moved(con) and state == "none"
    top = f"<h1>Facebook Page</h1>{steer(app)}{refused(err)}{deleted_note(app)}{connection(app, con) if moved else ''}"
    top += f'{KEY_IS}<div id="fbkey">{no_key(app, con) if state == "none" else key_entry(app)}</div>{ONLY_HERE}'
    crumbs, eye = [MORE, (HOME[0], None)], watch(app) if state != "none" else ""
    if not s["ready"] and not moved:
        new = "" if s["started"] or state != "none" else (
            "<p>Customers message your Page. The app shows those messages next to an order form, and you save each order.</p><ul><li>Levain sends a reply only when you press Send.</li>"
            "<li>Setup has five steps. You can stop and come back.</li><li>Meta, which runs Facebook, may have to approve it first. It approves only registered businesses, so setup may not be possible for every shop.</li></ul>")
        return page("Facebook Page", f"{top}{new}{questions_link()}{eye}", crumbs, "/facebook")
    later = '<p class="dim">You can change this on the computer running the app.</p>'
    if app.local:
        phones = phone_switch(app, "Untick this to read chats only on this computer.")
    else:
        phones = f"<p>{'Shown on phones. Anyone on your Wi-Fi who opens the app can read them too.' if s['lan'] else 'Shown only on the computer.'}</p>{later}"
    n, day = s["auto"] or (0, "")
    last = f"{n} {'chat' if n == 1 else 'chats'} on {short(day)}" if n else "none yet"
    return page("Facebook Page", f"""{top}<h2>Chats on phones</h2>{phones}
<h2>Replies</h2><p>Levain sends a reply only when you press Send.</p>{questions_link()}
<h2>Order form for customers</h2><p class="dim">Paste this into your Page's replies.</p>{template(app)}
<h2>Old chats</h2><p>{RULE_90} If the customer writes again, or you move the chat to To do, the count stops.</p><p>To do chats are never deleted automatically. Orders, customers and everything on Facebook stay.</p>
<p class="dim">Last automatic deletion: {last}.</p>{eye}""", crumbs, "/facebook")


def questions_link():
    return f"<h2>Questions in Messenger</h2><p>New customers can tap a question and get the answer at once.</p><p>{go(A.AT, 'Questions in Messenger', 'button quiet')}</p>"


def phone_switch(app, hint):
    s = app.fb.state
    if app.anywhere:  # the server cannot tell a phone from a computer
        return "<p>Anyone you allow into your Tailscale network who can open this app can read these chats.</p>"
    return (f'<form method="post" action="/facebook" data-auto><input type="hidden" name="do" value="lan"><label class="tickrow"><input type="checkbox" name="lan" value="1"{" checked" if s["lan"] else ""} '
            f'data-on="Saved. Chats are shown on phones." data-off="Saved. Chats are hidden on phones."><span>Show Facebook chats on phones<small>Anyone on your Wi-Fi who opens the app can read them too. {hint}</small></span></label><p role="status"></p></form>')


def settings_post(app, con, args, form):
    fb, do = app.fb, form.get("do")
    if do == "hide":
        fb.set(hide=True)
        fb.flash = ("Hidden. You can set it up later under More, Facebook Page.", None)
        return "/orders"
    if do == "lang":
        fb.set(tlang="th" if form.get("lang") == "th" else "en")
        return "/facebook"
    need_computer(app)
    if do == "checkkey":
        fb.check_key()
    if do == "seen":
        fb.set(gone=None)
    if do == "lan" and app.anywhere:
        raise NotAllowed("There is no such switch here: any device that can open the app can read the chats.")
    if do == "lan":
        fb.set(lan=form.get("lan") == "1")
    return "/facebook"


def check_result(app):
    """On the delete page: what Facebook said to the latest press of Check key."""
    fb, told = app.fb, app.fb.told
    if fb.probe:
        return "<p>Checking…</p>"
    if fb.slow():
        return tell("Could not check: Facebook asked us to slow down", f"Try again at about {F.clock(fb.state['slow_until'])}. You can still delete the key here.")
    if not told or told[0] == "slow" or F.now() - told[1] > 600:
        return ""
    return {"ok": tell("Facebook still accepts this key", "If you already removed the app, that has not cancelled the key so far. You can check again, but only until you delete the key here."),
            "rejected": '<p class="ok" role="status">Facebook rejects this key now. You can delete it here.</p>',
            "perm": tell("Facebook refused permission", "This does not show that the key is cancelled. It may still be valid."),
            "offline": tell("Could not check: no internet", "You can still delete the key here."),
            "fb": tell("Could not check: Facebook is not responding", "You can still delete the key here.")}[told[0]]


def key_delete_page(app, con, args, form, err):
    fb, state, crumbs = app.fb, app.fb.key_state(), [MORE, HOME, ("Delete key", None)]
    if not app.local:
        return page("Delete key", f"<h1>Use the computer</h1><p>You can delete the Facebook key only on the computer running Levain: More, then Facebook Page.</p>{acts(go('/facebook', 'Back', 'button quiet'))}", crumbs, "/facebook")
    if state == "none":
        return settings_page(app, con, args, form, err)
    name, added = key_names(app)
    stops = "" if state == "orphan" else "<li>Levain stops getting messages and sending replies.</li>"
    setup = "<li>Your place in setup is not kept.</li>" if state == "setup" else ""
    said_ = check_result(app)
    check = f'<p>{check_button("Check again" if said_ else "Check key")}</p>' if fb.checkable() and not fb.probe and not fb.slow() else ""
    chats = "" if state != "on" or not fb.chats else f"""<fieldset class="pick"><legend>Chats already in this copy</legend>
<label><input type="radio" name="chats" value="keep"{" checked" if form.get("chats") != "delete" else ""}><span>Keep them to read<small>{STILL_90} To do chats stay until you delete them.</small></span></label>
<label><input type="radio" name="chats" value="delete"{" checked" if form.get("chats") == "delete" else ""}><span>Delete them too<small>They stay in Messenger. Levain's backups do not have them.</small></span></label></fieldset>"""
    return page("Delete key", f"""<h1>Delete this Facebook key?</h1>{refused(err)}<p><strong>{name}</strong><br><span class="dim">{added}</span></p>
<ul>{stops}<li>Orders and customers stay.</li>{setup}<li>To connect again, you need a new key from Meta.</li></ul>
<section class="card cancel"><h2>This does not cancel the key at Facebook</h2><p>Deleting removes it from this copy of Levain only. It may still work at Facebook. Other copies of Levain, or backups of {same_place(app)}, may still have it.</p>{at_meta(True)}
<div id="fbkey" aria-live="polite">{said_}{check}</div></section>
<form id="delkey" method="post" action="/facebook/delete">{chats}<p id="delwait" role="status" hidden>Waiting for a reply that is being sent. Then Levain deletes the key.</p>
{acts("<button>Delete key</button>", go("/facebook", "Keep the key", "button quiet"))}</form>{watch(app)}""", crumbs, "/facebook")


def key_delete_post(app, con, args, form):
    need_computer(app)
    try:
        app.fb.delete_key(con, form.get("chats") == "delete")
    except F.KeyStays:
        raise BookError("The key was not deleted\nLevain could not remove it. Try again. If it fails again, restart Levain and delete the key then.") from None
    return "/facebook"


def stop_page(app, con, args, form, err):
    s, crumbs = app.fb.state, [MORE, HOME, ("Stop setup", None)]
    if not app.local:
        return page("Stop setup", "<h1>Continue on the computer</h1><p>You can stop setup only on the computer running the app.</p>", crumbs, "/facebook")
    if app.fb.has_key():
        return key_delete_page(app, con, args, form, err)
    if not s["started"]:
        return settings_page(app, con, args, form, err)
    return page("Stop setup", f"""<h1>Stop Facebook setup?</h1><ul><li>You keep adding orders by hand, as you do now.</li><li>Orders and customers stay as they are.</li>
{f"<li>Chats you kept earlier stay, to read. {STILL_90}</li>" if app.fb.chats else ""}<li>Your place in setup is not kept.</li>
<li>The setup card on Orders goes away. To start again, open More, then Facebook Page.</li></ul>{acts(act("stop", "Stop setup"), go(f"/facebook/setup/{place(s)}", "Go back to setup", "button quiet"))}
<p class="dim">The app you made at Meta stays there until you delete it on Meta's page.</p>""", crumbs, "/facebook")


def stop_post(app, con, args, form):
    need_computer(app)
    if app.fb.has_key():  # an old page: there is one way to delete a key
        return "/facebook/delete"
    if not app.fb.state["ready"]:
        app.fb.stop(con)
        app.fb.flash = ("Facebook setup is stopped. Add orders by hand, as before. To start again, open More, then Facebook Page.", None)
    return "/orders"


# ---- setup ----

KEY_HELP = {
    "empty": ("Paste the key from Meta first.", ""),
    "rejected": ("Facebook did not accept this key.", "Copy the whole key and paste it again. If that fails, choose Generate beside your Page for a new one."),
    "person": ("This key is for a person, not a Page.", "At Meta, choose Generate beside your Page's name and paste that key."),
    "perm": ("This key cannot read your Page's messages.", "At Meta, generate the key again and agree to everything it asks about messages. Use an account that can answer the Page's messages."),
    "offline": ("No internet, so the key was not checked.", "Reconnect, then press Check key. What you pasted is still here."),
    "fb": ("Facebook is not responding.", "Your key may be fine. Wait a minute, then press Check key."),
    "other": ("That key belongs to another Page, so it was not saved.", "At Meta, choose Generate beside the right Page and paste its key. To use a different Page, delete this key first."),
    "nameless": ("The key works, but the app cannot tell which Page it is for.", "Send your Page a message from another Facebook account, then press Check key again.")}


def key_answer(kind, until):
    """For app.js. The key itself is never sent back."""
    if kind == "ok":
        return {"ok": True}
    if kind == "slow":
        return {"wait": max(5, until - F.now()),
                "html": slow_note(f"The key has not been checked yet, and it may be fine. Leave this page open: it checks again by itself at about {F.clock(until)}.")}
    title, text = KEY_HELP[kind]
    return {"clear": kind == "other", "html": f'<p class="err">{title}</p>' + (f"<p>{text}</p>" if text else "")}


def setup_page(app, con, args, form, err):
    fb, s, n = app.fb, app.fb.state, int(args[0])
    moved = fb.moved(con)
    if s["ready"] and n == 5:
        return ready_page(app)
    again = s["ready"] or moved
    if again and n != 3:
        return settings_page(app, con, args, form, err)
    if not again:
        n = min(n, place(s))
    replaces = tell("The new key replaces the old one in Levain", "The old key may still work at Facebook.") if n == 3 and app.local and fb.has_key() and (again or app.edit) else ""
    body, told = (step_1, step_2, step_3, step_4, step_5)[n - 1](app), refused(err)
    if again:
        text = "Your orders and customers are here. You need a new key, then you choose which chats to bring in." if moved else "Your chats and orders stay. You only need a new key."
        return page("Connect again", f'<h1>Connect again</h1><p class="dim">{text}</p>{told}{replaces}{body}{acts(go("/facebook", "Cancel", "button quiet"))}', [MORE, HOME, ("Connect again", None)], "/facebook")
    items = bar = ""
    for k, title in enumerate(STEPS, 1):
        past, here = k <= s["past"], k == n
        ticked = past and not here
        inner = f'<span class="n" aria-hidden="true">{"✓" if ticked else k}</span><span>{title}{"<span class=sr>, done</span>" if ticked else ""}</span>'
        inner = f'<a href="/facebook/setup/{k}">{inner}</a>' if k <= place(s) and not here else f'<span class="st"{" aria-current=step" if here else ""}>{inner}</span>'
        items += f'<li{" class=past" if past else ""}>{inner}</li>'
        bar += f'<li class="{"here" if here else "past" if past else ""}"></li>'
    items = f'<ol class="steplist">{items}</ol>'
    foot = acts(go(f"/facebook/setup/{n - 1}", "Back", "button quiet") if n > 1 else "", act("later", "Finish later", "quiet", f"/facebook/setup/{n}"))
    return page("Facebook setup", f"""<div class="wiz"><div class="wideonly"><p class="dim">Facebook setup</p>{items}</div><div><div class="narrow"><p class="dim">Facebook setup, step {n} of 5</p><ol class="prog" aria-hidden="true">{bar}</ol></div>
<h1 data-focus>{STEPS[n - 1]}</h1>{told}{replaces}{body}<div class="foot">{foot}</div><details class="narrow"><summary>All five steps</summary>{items}</details></div></div>""", [MORE, HOME, ("Setup", None)], "/facebook")


def tick(name, text, small="", on=False, value="1", kind="checkbox"):
    return f'<label class="tickrow"><input type="{kind}" name="{name}" value="{e(value)}"{" checked" if on else ""}><span>{e(text)}{f"<small>{e(small)}</small>" if small else ""}</span></label>'


def waiting(title, text=""):
    return f'<div class="card" role="status"><h2>{title}</h2><div class="wait"><i></i></div>{f"<p>{text}</p>" if text else ""}</div>'


def step_1(app):
    past = app.fb.state["past"] > 0
    where = "" if app.anywhere else ('<p class="ok">You are on the computer running the app</p>' if app.local
             else '<p class="err">You are on a phone. You can read along here, but steps 3 to 5 must be done on the computer running the app.</p>')
    return f"""<p>Your Page's messages will appear in this app, next to an order form. Levain sends a reply only when you press Send, and you save every order.</p>
<p id="online" role="status"{' data-ok="The app can reach Facebook" data-no="The app cannot reach Facebook. Try again in a minute."' if app.anywhere else ""}>Checking the internet…</p>{where}<form method="post">{tick("manage", "I manage the shop's Facebook Page", on=past)}{tick("sign", "I can sign in to the Facebook account that manages it", on=past)}
<div class="note"><p><strong>This may not work for every shop.</strong> Meta, which runs Facebook, may have to approve it first, and it approves only registered businesses. Step 4 shows whether you need that. You can stop at any time, and adding orders by hand works as usual.</p></div>
{acts('<button name="do" value="next">Continue</button>')}</form>"""


def step_2(app):
    return f"""<p>Facebook shares a Page's messages only with an “app” registered at Meta. You make one here. It is only for your shop.</p><p>{out(META, "Open Meta for Developers")}</p>
<ol class="how"><li>Sign in with the Facebook account that manages your Page. If Meta asks you to register as a developer, follow its steps.</li>
<li>Choose <strong>Create App</strong>. Name it something like “Sourdough orders”. Meta does not allow “Facebook” or “FB” in the name.</li>
<li>When asked what the app is for, choose the option about <strong>messages on Messenger</strong>.</li><li>Continue until the app's own page opens.</li></ol>
<details><summary>Meta's page looks different</summary><p>Meta renames its buttons. Look for a way to create an app, then for a purpose that mentions talking to customers on Messenger. At last check it was called “Engage with customers on Messenger from Meta”.</p>
<p>If Meta asks for a business, choose the one that owns your Page.</p></details>{acts(act("next", "I have created it"))}"""


def step_3(app):
    fb, s = app.fb, app.fb.state
    if not app.local:
        return computer_card("The key opens your Page's messages, and this Wi-Fi connection is not protected. Enter it only on the computer running the app.")
    works = '<p class="ok">The key works and can read messages</p>'
    if fb.pending and fb.pending["page"]:
        return (f'<div class="card" role="status">{works}<h2>Is this your shop\'s Page?</h2><p class="big">{e(fb.pending["page"]["name"])}</p>'
                + acts(act("yes", "Yes, use this Page"), act("no", "No, another Page", "quiet")) + "</div>")
    if fb.pending:
        rows = "".join(tick("page", o["name"], value=o["id"], kind="radio") for o in fb.pending["options"])
        buttons = acts('<button name="do" value="yes">Use this Page</button>', '<button class="quiet" name="do" value="no">Neither</button>')
        return f'<div class="card">{works}<form method="post"><fieldset class="pick"><legend>Which of these is your shop\'s Page?</legend>{rows}</fieldset>{buttons}</form></div>'
    if s["past"] >= 3 and not s["ready"] and fb.key() and not app.edit:
        return (f'<p class="ok"><strong>Connected to {e(s["page"]["name"])}</strong></p><p>The key is saved on ' + host(app) + '. It is not shown again.</p>'
                + acts(go("/facebook/setup/4", "Continue"), go("?edit=1", "Use a different key", "button quiet")))
    kept = "It is kept on your private server" if app.anywhere else "It stays on this computer"
    advice = "<p>Use a computer for this step: copying the key at Meta is hard on a phone.</p>" if app.anywhere else ""
    return f"""{advice}<p>{out(META, "Open your app at Meta")}</p><ol class="how"><li>In your app, open <strong>Messenger API Settings</strong>. It may be under Customize.</li>
<li>Find <strong>Generate access tokens</strong> and choose <strong>Connect</strong>. Pick your shop's Page and save.</li><li>Next to the Page's name, choose <strong>Generate</strong>.</li>
<li>Copy the long key Meta shows. Meta calls it an access token.</li></ol><details><summary>Meta's page looks different</summary><p>Look for the Messenger settings, then a list of Pages. You need the key made beside your Page's name, not one for your own account.</p></details>
<h2>Paste the key</h2><form id="keyform" method="post" action="/facebook/key"><div class="field"><label for="key">Page key</label><input id="key" name="key" type="password" autocomplete="off" spellcheck="false" aria-describedby="keymsg keyhelp">
<div id="keymsg" role="alert"></div><p class="dim" id="keyhelp">{kept} and is never in your backups. Treat it like a password.</p></div>
<div id="keywait" role="status" hidden><p>Checking with Facebook…</p><div class="wait"><i></i></div></div>{acts("<button>Check key</button>")}</form>"""


def trouble_line(app):
    """Inside setup: why the last look at Facebook failed."""
    s = app.fb.state
    if app.fb.slow():
        return slow_note(f"The app tries again by itself at about {F.clock(s['slow_until'])}. You can leave this page.")
    title, text = {"offline": ("No internet", "Connect this computer. The app keeps trying."), "fb": ("Facebook is not responding", "The app keeps trying."),
                   "expired": ("Facebook no longer accepts the key", "Go back to step 3 and use a different key."),
                   "perm": ("Facebook refused permission", "The key may still be valid, but it cannot read your Page's messages. Go back to step 3, make a new key, and agree to everything Facebook asks about messages.")}.get(s["trouble"], ("", ""))
    return warn(title, text) if title else ""


def step_4(app):
    fb, s, t = app.fb, app.fb.state, app.fb.state["t"]
    if not app.local:
        return computer_card("This step shows who has written to your Page, so it opens only on the computer running the app.")
    name = e(s["page"]["name"])
    if s["past"] >= 4:
        return f'<p class="ok"><strong>Customers\' messages get through</strong></p>{acts(go("/facebook/setup/5", "Continue"))}'
    for state, missing, back, job in (("found", fb.people is None, "look", "look"), ("arrived", not fb.arrived, "wait", "test")):
        if t == state and missing:  # the app was restarted: names are kept in memory only, so look again
            t = back
            if not fb.busy() and not fb.slow():
                fb.ask(job)
    if t == "look":
        if fb.slow():
            return slow_note(f"The app looks for customers' chats by itself at about {F.clock(s['slow_until'])}. You can leave this page.") + watch(app, True)
        return waiting("Looking for customers' chats", "If some can be read already, you may not need a test message.") + watch(app, True)
    if t == "found":
        rows = "".join(tick("real", p["name"], f"Last message: {F.stamp(p['t'], True)}", value=p["id"], kind="radio") for p in fb.people)
        return f"""<p class="ok" role="status"><strong>The app can already read these chats</strong></p><form method="post"><fieldset class="pick"><legend>Which of these people is an ordinary customer?</legend>
<p class="dim">Choose someone who does not help run the Page or the Meta app. That shows customers' messages get through.</p>{rows}{tick("real", "None of them, or I am not sure", value="no", kind="radio")}</fieldset>{acts('<button name="do" value="real">Continue</button>')}</form>"""
    if t == "arrived":
        a = fb.arrived
        return f"""<div class="card"><p class="ok" role="status"><strong>A message arrived</strong></p><p class="only"><strong>{e(a["name"])}</strong>, {F.stamp(a["t"], True)}
{e(a["text"])}</p></div><form method="post"><fieldset class="pick"><legend>Does {e(a["name"])} help run the Page or the Meta app?</legend>{tick("role", "No, they are like any customer", value="no", kind="radio")}{tick("role", "Yes, or I am not sure", value="yes", kind="radio")}</fieldset>
{acts('<button name="do" value="role">Continue</button>')}</form>"""
    if t == "wait":
        last = f"Last checked at {F.stamp(s['last_ok'], True)}. " if s["last_ok"] else ""
        if fb.slow():
            bad, press = "", ""
            slow = f"<p><strong>Facebook asked us to slow down.</strong> The next check is at about {F.clock(s['slow_until'])}. A message sent now still counts.</p>"
        else:
            bad, slow, press = trouble_line(app), "", "<p>Checking…</p>" if fb.busy() else acts(act("stuck", "It was sent: check now", "quiet"))
        return f"""{bad}<div class="card" role="status"><h2>Waiting for a new message</h2><div class="wait"><i></i></div>{slow}<p>{last}The app checks every 5 minutes.</p>{press}</div>
<p>You can use other screens while you wait. Keep the app running.</p>{watch(app, True)}"""
    if t == "role":
        return warn("This test does not count", "Facebook always lets the app see messages from people who help run it. Customers' messages could still be missing. Ask someone else to send one.",
                    act("start", "Test with someone else", "quiet"))
    if t == "none":
        why = "You said the Meta app is published, so Meta probably has to approve it too." if s["pubd"] else "The Meta app probably has to be published first. Meta may also have to approve it."
        return f"""{trouble_line(app)}<h2>Nothing has arrived yet</h2><p>Look for the test message in Messenger first.</p><p>{out(INBOX, "Open your Page's messages")}</p>
<div class="card"><h3>It is not in Messenger</h3><p>It was not sent, or it went to another Page. The app is connected to <strong>{name}</strong>. Ask them to check and send it again.</p>{act("start", "Test again", "quiet")}</div>
<div class="card"><h3>It is in Messenger, but not here</h3><p>{why}</p>{act("gate" if s["pubd"] else "pub", "See what to do")}</div>{watch(app, True)}"""
    stop = go("/facebook/stop", "Stop setup", "button quiet")
    if t == "pub":
        rows = "".join(tick("tick_" + k, a, b, k in s["ticks"]) for k, (a, b) in TICKS.items())
        return f"""<h2>Publish the Meta app</h2><p>A new Meta app starts in development. Until it is published, Meta may show it only messages from people who run it. This app cannot see that setting, so look on your app's page at Meta.</p>
<p>{out(META, "Open your app at Meta")}</p><p>{act("pubd", "It is already published", "quiet")}</p><form method="post" data-auto><input type="hidden" name="do" value="ticks"><fieldset><legend>What Meta asks for first</legend>
<p class="dim">In your app's settings, under Basic. Tick what you have filled in. Your ticks are kept.</p>{rows}</fieldset><p role="status"></p></form>
<p>{act("page", "I do not have these web pages", "quiet")}</p><p>Then look for a way to publish the app or switch it to live.</p>
<div class="note"><p><strong>Before you spend time on this:</strong> publishing may not be enough. Meta may also have to approve the app, and it approves only registered businesses.</p>{act("gate", "My shop is not registered", "quiet")}</div>{acts(act("published", "I published it: test again"))}"""
    if t == "page":
        return f"""<h2>You need a public web page</h2><p>Meta asks for two web addresses that anyone can open. This app runs only on your computer, so it cannot provide them.</p>
<div class="card"><h3>Your shop has a website</h3><p>Add two pages to it, or ask the person who looks after it.</p></div><div class="card"><h3>Your shop has no website</h3><p>You need a small one first. Two plain pages of text are enough to start. Ask someone who can set it up with you.</p></div>
<h3>What the privacy page should say</h3><ul><li>Your shop's name and how to contact you.</li><li>That you read messages sent to your Page, to take orders.</li><li>What you keep: names, messages, phone numbers, addresses and orders.</li><li>Where it is kept, and who can see it.</li><li>How long you keep messages: until {F.KEEP_DAYS} days after the chat is finished.</li><li>How someone can ask you to delete it.</li></ul>
<h3>What the terms page should say</h3><p>How ordering from your shop works, in your own words: ordering, paying, delivery and changes.</p><p class="dim">This is a starting list, not legal advice.</p>{acts(act("pub", "I have both addresses"))}
<p>Without them, setup cannot go further. Use Finish later to keep your place, or stop.</p>{acts(stop)}"""
    if t == "gate":
        first = "The Meta app is published, but customers' messages still do not arrive. Meta probably has to approve it." if s["pubd"] else "Publishing alone may be enough. If it is not, Meta has to approve the app."
        other = act("ask", "My shop is registered: see the steps", "quiet") if s["pubd"] else act("pub", "Try publishing first", "quiet")
        return f"""<h2>You may not be able to get approval</h2><p>{first}</p><div class="card"><p><strong>Meta approves only businesses registered with the local authorities.</strong> It asks for papers such as a business registration or a tax certificate.</p>
<p>If your shop is not registered, Meta will probably say no. Nothing in this app can change that.</p><p>{out(RULE, "Read Meta's rule")}</p></div><p>If you stop, you keep adding orders by hand, as you do now. You can start again if this changes.</p>
{acts(go("/facebook/stop", "Stop setup"), other)}"""
    if t in ("appr", "applied"):
        steps = f"""<p>{out(META, "Open your app at Meta")}</p><ol class="how"><li><strong>Ask for Advanced Access</strong> to each permission below. Look for App Review, or the permissions of your Messenger use case.</li>
<li><strong>Verify your business.</strong> This comes with Advanced Access. The business must be registered with the local authorities. Someone who manages it at Meta does this, and Meta asks for documents.</li>
<li><strong>Answer Meta's review</strong>, if it asks for one. Say the app reads and answers your own Page's messages to take orders.</li></ol>
<div class="field"><label for="perm">Permissions to ask for</label><textarea id="perm" class="perm" readonly rows="5" spellcheck="false">{PERMISSIONS}</textarea><p class="dim">Meta may show some of these as already included.</p></div>{acts(copy("perm", "Copy list"))}"""
        if t == "appr":
            return f"""<h2>Ask Meta for approval</h2><p>The key works and the Meta app is published, but customers' messages are still not getting through. Meta probably has to allow it. Meta calls this <strong>Advanced Access</strong>.</p>
{steps}{acts(act("applied", "I have asked Meta"), stop)}"""
        return f"""<div class="card" role="status"><h2>Waiting for Meta</h2><p>You noted on {long(s["applied"])} that you asked Meta. This app cannot see Meta's answer, and we cannot say how long it takes. Meta shows the progress on your app's page.</p>
{acts(act("start", "Test again"), go("/facebook/stop", "Meta said no: stop setup", "button quiet"))}</div><p>Keep adding orders by hand. Step 4 stays open until a customer's message arrives.</p><details><summary>What to ask Meta for</summary>{steps}</details>"""
    none = note("<p>No customers' chats could be read yet. That does not mean anything is wrong, so please send a test message.</p>") if s["none"] else ""
    return f"""{none}{trouble_line(app)}<p>This checks that real customers' messages arrive. Ask a friend to send one to <strong>{name}</strong>.</p>
<div class="note"><p><strong>It must be someone who does not help run the Page or the Meta app.</strong> A message from you would arrive even if customers' messages do not.</p></div>
<div class="field"><label for="ask">Message to send your friend</label><textarea id="ask">Hi! Could you send the word “test” to our Facebook Page, please?</textarea></div>{acts(copy("ask", "Copy"))}{acts(act("start", "Start the test"))}"""


def step_5(app):
    fb, s = app.fb, app.fb.state
    if not app.local:
        return computer_card("This step shows who has written to your Page, so it opens only on the computer running the app.")
    job, chosen = fb.busy() or s["again"], s["picked"]
    if chosen is not None and job == "bring":
        if fb.slow():
            return slow_note(f"Your choices are kept. The app brings the chats in by itself at about {F.clock(s['slow_until'])}, then finishes setup. You can leave this page.") + watch(app, True)
        return waiting("Bringing in the chats") + watch(app, True)
    if fb.people is None:
        if fb.slow():
            return slow_note(f"The app lists your Page's chats by itself at about {F.clock(s['slow_until'])}. You can leave this page.") + watch(app, True)
        if s["trouble"] and not job:
            return warn("The chats could not be fetched", "Nothing is lost. Check the internet, then try again.", act("list", "Try again", "quiet"))
        if not job:
            fb.ask("choices")
        return waiting("Looking for chats") + watch(app, True)
    failed = warn("The chats could not be fetched", "Nothing is lost, and your choices are kept. Check the internet, then press Finish setup again.") if chosen is not None and s["trouble"] else ""
    week = F.now() - 7 * 86400
    rows = "".join(tick("pick_" + p["id"], p["name"] or F.NAMELESS, f"Last message: {F.stamp(p['t'], True)}", p["t"] >= week if chosen is None else p["id"] in chosen) for p in fb.people)
    return f"""{failed}<p>Choose which chats to bring in now. Any other chat appears when that person next writes.</p><form method="post" id="picks"><fieldset><legend>Chats on your Page</legend>{rows or "<p>No chats yet.</p>"}</fieldset>
<p class="dim">Chats from the last 7 days are ticked.</p></form><h2>Chats on phones</h2>{phone_switch(app, "Untick this to read chats only on this computer. You can change it later.")}{acts('<button form="picks" name="do" value="finish">Finish setup</button>')}"""


def setup_post(app, con, args, form):
    fb, s, n, do = app.fb, app.fb.state, int(args[0]), form.get("do")
    here = f"/facebook/setup/{n}"
    if do == "later":
        if not s["ready"]:
            fb.set(started=True)
            fb.flash = (f"Your place is kept at step {place(s)}.", None)
        return "/facebook"
    if do == "lang" and s["ready"]:
        fb.set(tlang="th" if form.get("lang") == "th" else "en")
        return here
    if n >= 3:
        need_computer(app)
    if n == 3 and do == "no":
        fb.pending = None
        return here + "?edit=1"
    if n == 3 and do == "yes":
        was = s["ready"]
        fb.accept(con, form.get("page", ""))
        if was:
            fb.flash = ("New key saved.", None)
            return "/facebook"
        return f"/facebook/setup/{place(fb.state)}"
    if s["ready"]:
        return "/facebook"
    if n > place(s):
        return f"/facebook/setup/{place(s)}"
    if n in (1, 2) and do == "next":
        if n == 1 and (form.get("manage") != "1" or form.get("sign") != "1"):
            raise BookError("Two things first\nTick both boxes. If you cannot, ask the person who manages the Page to do this with you.")
        if n == 1 and form.get("online") != "1":
            raise BookError("No internet\nConnect this computer, then try again.")
        fb.set(started=True, past=max(s["past"], n))
        return f"/facebook/setup/{n + 1}"
    if n == 4 and s["past"] == 3:
        return test_post(fb, s, do, form)
    if n == 5 and do == "list":
        fb.ask("choices")
    if n == 5 and do == "finish":
        fb.set(picked=[k[5:] for k in form if k.startswith("pick_") and F.SLUG.fullmatch(k[5:])], trouble=None)
        fb.ask("bring")
    return here


def test_post(fb, s, do, form):
    if do in ("start", "published"):
        fb.arrived = None
        fb.set(t="wait", none=False, test_from=F.now(), tests=0, last_try=F.now(), pubd=s["pubd"] or do == "published")
    elif do == "stuck" and s["t"] in ("wait", "none"):
        fb.check_now()
    elif do == "ticks":
        fb.set(ticks=[k for k in TICKS if form.get("tick_" + k) == "1"])
    elif do in ("pub", "page", "gate"):
        fb.set(t=do)
    elif do == "pubd":
        fb.set(t="gate", pubd=True)
    elif do == "ask":
        fb.set(t="appr")
    elif do == "applied":
        fb.set(t="applied", applied=db.now().date().isoformat())
    elif do == "real" and fb.people is not None:
        if form.get("real") not in ["no"] + [p["id"] for p in fb.people]:
            raise BookError("Choose an answer")
        if form["real"] != "no":
            return passed(fb)
        fb.set(t="idle")
    elif do == "role" and fb.arrived:
        if form.get("role") not in ("yes", "no"):
            raise BookError("Choose an answer")
        if form["role"] == "no":
            return passed(fb)
        fb.set(t="role")
    return "/facebook/setup/4"


def passed(fb):
    fb.people = fb.arrived = None
    fb.set(past=4, t="idle", applied=None)
    fb.ask("choices")
    return "/facebook/setup/5"


def ready_page(app):
    name = e(app.fb.state["page"]["name"])
    return page("Connected", f"""<h1 data-focus>Your Page is connected</h1><p class="ok">New messages to {name} now appear under Orders, in Chats.</p>
<p>{"The app checks all the time, even when your own computer is off." if app.anywhere else "The app keeps checking while it is running on this computer. If the computer was off, it catches up when you start it."}</p>{acts(go("/chats", "Open chats"))}
<h2>Ask for orders the same way each time</h2><p>Send customers this form, so every message has what you need.</p>{template(app)}""", [MORE, HOME, ("Setup", None)], "/facebook")


# ---- chats ----

def get_chat(app, key):
    c = app.fb.chats.get(key)
    if not c:
        raise NotFound
    return c


def about_link(con, c):
    """(customer, latest order) this chat belongs to."""
    k = F.link(con, c["id"])
    who = Z.get_customer(con, k["customer_id"]) if k and k["customer_id"] else None
    return who, next(reversed(M.of_chat(con, c["id"])), None)


def order_text(con, o):
    return f"{O.loaves_text(O.lines(con, o['id']))}, {long(o['delivery_date'])}" + (" (waiting)" if o["status"] == "waiting" else "")


def said(m):
    return m["text"] if m["kind"] == "text" else "Sent a photo" if m["kind"] == "photo" else "Sent something this app cannot show"


def order_line(con, o):
    return f"#{o['id']} · {O.loaves_text(O.lines(con, o['id']))}, {short(o['delivery_date'])}" + (" (waiting)" if o["status"] == "waiting" else "")


def bubble(app, c, m, extra=""):
    """One message. extra: what the chat adds below it."""
    shop = e((app.fb.state["page"] or {}).get("name") or "You")
    who = (shop + (", automatic answer" if m.get("auto") else "")) if m["me"] else e(c["name"])
    text = e(m["text"]) if m["kind"] == "text" else said(m) + ". Open Messenger to see it."
    return f'<li{" class=us" if m["me"] else ""}><small>{who}, {F.stamp(m["t"], True)}{". Sent" if m.get("sent") else ""}</small>{text}{extra}</li>'


def hidden_page():
    return page("Chats", f"""{Z.order_tabs("/chats")}<h1>Chats</h1><div class="card"><h2>Chats are turned off on phones</h2><p>You can read them on the computer running the app. Adding orders works here as usual.</p>
<p>To turn them on, open More, then Facebook Page, on the computer.</p></div>""", at="/orders")


def going_soon(chats):
    """The last two weeks of Done chats that have no order: the one thing worth a second look."""
    if not chats:
        return ""
    chats.sort(key=F.due)
    first, day = chats[0], short(str(F.due(chats[0])))
    if len(chats) == 1:
        return note(f"<p><strong>A Done chat with no order will be deleted {day}</strong></p><p>If {e(first['name'])} asked for bread, open the chat and save the order. To keep the messages, move the chat to To do.</p>"
                    f"<p>{go('/chats/' + first['slug'], 'Open chat', 'button quiet')}</p>")
    return note(f"<p><strong>{len(chats)} Done chats with no order will be deleted soon, the first {day}</strong></p><p>If they asked for bread, open the chat and save the order. To keep the messages, move the chat to To do.</p>"
                f"<p>{go('/chats/done', 'Open the Done list', 'button quiet')}</p>")


def deleted_page():
    return page("Deleted chat", f"""<h1>These messages were deleted</h1><p>You deleted them, or {F.KEEP_DAYS} days passed after the chat was marked done. Your orders and customers stay, and nothing changed on Facebook.</p>
<p>If this person writes again, the chat returns with only the new messages.</p>{acts(go("/chats", "Back to chats"))}""", [CHATS, ("Deleted chat", None)], "/orders")


def chats_page(app, con, args, form, err):
    fb, s, done = app.fb, app.fb.state, bool(args[0])
    if not may_read(app):
        return hidden_page()
    head = f'{Z.order_tabs("/chats")}<h1>Chats</h1>{steer(app)}{A.reminder(app, con)}'
    moved = fb.moved(con)
    if not s["ready"] and not fb.chats and not moved:
        return page("Chats", f"{head}<p>Connect your Facebook Page to see its chats here.</p><p>{go('/facebook', 'Set it up')}</p>", at="/orders")
    head += f'<div id="fbconn">{connection(app, con, True)}</div>'
    if moved:
        return page("Chats", head, at="/orders")
    ending = {c["slug"] for c in fb.chats.values() if not c["todo"] and (F.due(c) - db.now().date()).days <= F.SOON_DAYS and not about_link(con, c)[1]}
    rows = sorted(fb.chats.values(), key=lambda c: (not (done and c["slug"] in ending), -c["msgs"][-1]["t"]))
    head += going_soon([fb.chats[k] for k in ending])
    items = ""
    for c in rows:
        if c["todo"] == done:
            continue
        who, _ = about_link(con, c)
        last, opened = c["msgs"][-1], [o for o in M.of_chat(con, c["id"]) if M.is_open(o)]
        line = (f"Order{'s' if len(opened) > 1 else ''}: {', '.join('#' + str(o['id']) for o in opened)}" if opened
                else f"Customer: {who['name']}" if who else "Not linked to a customer")
        tag = {"ask": '<span class="tag">Which order?</span>', "looks": '<span class="tag">Looks like an order</span>'}.get(M.state(c, opened), "")
        gone = "" if c["todo"] else f"<small>Will be deleted {short(str(F.due(c)))}</small>"
        new = ' <span class="count">New</span>' if c["new"] else ""
        text = ("You: " if last["me"] else "") + ", ".join(said(last).split("\n"))
        items += (f'<li{" class=new" if c["new"] else ""}><a href="/chats/{c["slug"]}"><span class="g"><span class="who">{e(c["name"])}</span>{new}'
                  f'<span class="snip">{e(text)}</span>{tag}<small>{e(line)}</small>{gone}</span><span class="when">{F.stamp(last["t"])}</span></a></li>')
    if rows:
        body = (f'<div class="seg" role="group" aria-label="Which chats to show"><a href="/chats"{"" if done else " aria-current=true"}>To do ({sum(c["todo"] for c in rows)})</a>'
                f'<a href="/chats/done"{" aria-current=true" if done else ""}>Done</a></div>')
        body += f'<p class="dim">Messages are deleted from this app {F.KEEP_DAYS} days after you mark a chat done. Orders and customers stay.</p>' if done else ""
        body += f'<ul class="list chats">{items}</ul>' if items else f'<p class="card">{"No chats are marked done." if done else "Nothing to do. New messages appear here."}</p>'
    else:
        name = e(s["page"]["name"])
        body = f'<div class="card"><h2>No chats yet</h2><p>A chat appears here within about 5 minutes of a customer messaging {name}, while this app is running.</p></div>'
    return page("Chats", f'{head}<div id="fblist">{body}</div>{watch(app) if s["ready"] else ""}', at="/orders")


def chats_post(app, con, args, form):
    need_chats(app)
    fb, do = app.fb, form.get("do")
    c = fb.chats.get(form.get("chat"))
    if do == "check" and fb.state["ready"]:
        fb.check_now()
    elif do == "restored":
        fb.set(restored=None)
    elif do == "undo" and c and not c["todo"]:
        fb.mark_done(c, False)
        fb.flash = ("Back in To do.", None)
    return "/chats"


def who_is(app, con, c, form, err):
    """First order from a chat: choose the customer, once. Nobody is linked without being chosen."""
    link, offer = '<input type="hidden" name="do" value="link">', ""
    named = c["name"] != F.NAMELESS
    for k, why, _ in O.matches(con, {"name": c["name"], "facebook": c["name"]}) if named and not err else ():
        about = ", ".join(x for x in (Z.about(con, k), ", ".join(why).capitalize()) if x)
        offer += (f'<div class="card"><p><strong>{e(k["name"])}</strong><br><span class="dim">{e(about)}</span></p>'
                  f'<form method="post" class="one">{link}<button name="use" value="{k["id"]}">Same person</button></form></div>')
    people = O.customers(con)
    values = {k["id"]: [k["name"]] for k in people}
    for r in con.execute("SELECT customer_id, value FROM customer_contact"):
        if r["customer_id"] in values:
            values[r["customer_id"]].append(r["value"])
    rows = "".join(f'<li data-text="{e(chr(10).join(values[k["id"]]))}"><button name="use" value="{k["id"]}">{e(k["name"])}<small>{e(Z.about(con, k)) or "No phone number"}</small></button></li>' for k in people)
    search = (f'<div class="field"><label for="find">Search by name, phone, LINE or Facebook name</label><input id="find" type="search" data-find autocomplete="off"></div>'
              f'<form method="post">{link}<ul class="people picks">{rows}</ul></form><p id="none" class="dim" hidden>No one matches.</p>') if people else ""
    new = (f'<h3>New customer</h3><form method="post" data-log>{Z.ENTER}<input type="hidden" name="do" value="add">{refused(err)}{Z.same_person(con, form, err)}'
           + Z.field("name", "Name", form.get("name", c["name"] if named else ""), extra=' autocomplete="off"')
           + Z.field("phone", "Phone number (optional)", form.get("phone", ""), "tel", ' autocomplete="off"')
           + '<p><button class="quiet">Add and continue to the order</button></p></form>')
    back = f'<p>{go("?#order", "Cancel", "button quiet")}</p>' if app.edit else ""
    return f"<h2>Who is {e(c['name'])}?</h2><p>Choose once. The app remembers this chat's customer.</p>{new if err else ''}{offer}{search}{'' if err else new}{back}"


def chat_order(con, c, who, form, err, opened=(), chosen=""):
    """chosen: the messages this order is for; without it, every message that has no order yet."""
    theirs = [m for m in c["msgs"] if not m["me"]]
    last, had = said(theirs[-1]) if theirs else "", {}
    for o in con.execute("SELECT o.*, b.bake_date FROM \"order\" o JOIN bake_cycle b ON b.id=o.bake_cycle_id WHERE o.customer_id=? AND o.status<>'cancelled' ORDER BY o.id", (who["id"],)):
        had[o["bake_date"]] = (f"<p><strong>Already ordered for this bake:</strong> {e(order_text(con, o))}.</p><p>To add loaves to it, change that order instead of saving a second one.</p>"
                               f"<p>{go('/orders/' + str(o['id']) + '?edit=1', 'Change that order', 'button quiet')}</p>")
    told = f'<details class="phoneonly"{" open" if len(last) > 60 else ""}><summary>Their last message</summary><p class="only card">{e(last)}</p></details>' if last else ""
    top = (f"<h2>New order</h2><p>For {e(who['name'])}. This does not change the other orders.</p><p>{go('?#order', 'Cancel', 'button quiet')}</p>" if opened else f"<h2>Order for {e(who['name'])}</h2>")
    body = Z.order_form(con, who, form, err, had=had).replace('<input type="hidden" name="token"', f'<input type="hidden" name="for" value="{e(chosen)}"><input type="hidden" name="token"', 1)
    return f'{top}<p>{go("?edit=1#order", "Wrong customer? Change", "button quiet")}</p>{told}{body}'


def hashed(m):
    """A short name for a message, for forms and addresses."""
    return F.slug(m["id"])[:10]


def move_form(con, k, ms, h, offer):
    """Tick boxes for one group of messages, and where they go."""
    ticks = "".join(f'<label class="tickmsg"><input type="checkbox" name="m_{hashed(m)}" value="1" checked><span>{e(said(m))}<small>{F.stamp(m["t"], True)}</small></span></label>' for m in ms)
    to = [(o["id"], e(order_line(con, o))) for o in offer if o["token"] != h] + [("new", "New order")] + ([] if h == M.NOT else [("x", "Not about an order")])
    places = "".join(f'<label class="tickmsg"><input type="radio" name="to" value="{v}"><span>{t}</span></label>' for v, t in to)
    return (f'<form class="card" method="post" data-move="{k}" hidden><input type="hidden" name="do" value="move"><h3>Move messages</h3><fieldset><legend>Which messages?</legend>{ticks}</fieldset>'
            f'<fieldset><legend>Move to</legend>{places}</fieldset><p class="err" role="alert" hidden></p>{acts("<button>Move</button>", """<button type="button" class="quiet" data-moving="">Cancel</button>""")}</form>')


def talk(app, con, c):
    """The messages, grouped by order once the chat has an open one."""
    all_ = M.of_chat(con, c["id"])
    orders = {o["token"]: o for o in all_}
    opened = [o for o in all_ if M.is_open(o)]
    looks = [m for m in c["msgs"] if M.looks_like_order(m) and m.get("to") in (None, M.ASK)]
    free = [m for m in looks if m.get("to") is None]

    def line(m):
        extra = ""
        if m in looks:
            extra = '<span class="tag">Looks like an order</span>'
            if m is (free or [None])[-1]:
                extra += '<button type="button" class="quiet phoneonly" data-tab="order">Create order</button>' if not opened else f'<a class="button quiet phoneonly" href="?new=1&amp;for={hashed(m)}#order">Create order</a>'
        return bubble(app, c, m, extra)

    if not opened:
        return f'<ul class="msgs">{"".join(line(m) for m in c["msgs"])}</ul>'
    offer = opened + [o for o in all_ if not M.is_open(o)][-3:]  # an older order can still be the right one
    out = ""
    for k, (h, ms) in enumerate(M.groups(c["msgs"], orders, opened)):
        msgs = f'<ul class="msgs">{"".join(line(m) for m in ms)}</ul>'
        mine = [m for m in ms if not m.get("auto")]
        if not mine:
            out += msgs
            continue
        form = move_form(con, k, mine, h, offer)
        if h == M.ASK:
            n = len(mine)
            ids = "".join(f'<input type="hidden" name="m_{hashed(m)}" value="1">' for m in mine)
            picks = "".join(f'<button class="quiet" name="to" value="{v}">{t}</button>' for v, t in [(o["id"], e(order_line(con, o))) for o in opened] + [("new", "New order"), ("x", "Not about an order")])
            some = f'<p><button type="button" class="quiet" data-moving="{k}">Choose one by one</button></p>' if n > 1 else ""
            out += (f'<section class="grp ask"><div class="gh"><h3>Which order?<small>Levain could not tell. Choose one for {f"these {n} messages" if n > 1 else "this message"}.</small></h3></div>{msgs}'
                    f'<div data-shown="{k}"><form method="post"><input type="hidden" name="do" value="move">{ids}<div class="choice">{picks}</div></form>{some}</div>{form}</section>')
            continue
        title = f"Order {e(order_line(con, orders[h]))}" if h in orders else "Not about an order" if h == M.NOT else ""
        word = 'Move<span class="sr"> these messages to another order</span>' if title else "Move these messages"
        out += (f'<section class="grp{" on" if h in orders else ""}"><div class="gh">{f"<h3>{title}</h3>" if title else "<span></span>"}'
                f'<button type="button" class="quiet" data-moving="{k}" data-shown="{k}">{word}</button></div><div data-shown="{k}">{msgs}</div>{form}</section>')
    return out


# ---- replying ----

def mode(app, c):
    """"send", or why this page can only copy."""
    s = app.fb.state
    if not app.sender:
        return "away" if app.anywhere else "phone"
    return "meta" if s["no_send"] else "off" if not s["ready"] else "send" if F.now() < app.fb.reply_by(c) else "late"


def time_left(app, c, how):
    """The line above the box: how long Facebook still takes a reply, or why it is copied instead."""
    name = e(c["name"])
    why = {"phone": "To send from Levain, use the computer running it. Here you can copy a reply and send it in Messenger.",
           "late": f"Facebook's 24-hour limit has passed, so Levain cannot send. Copy your reply and try in Messenger, or wait until {name} writes again.",
           "meta": "Meta does not let Levain send replies. Copy your reply, then send it in Messenger.",
           "off": "Your Page is not connected, so Levain cannot send. Copy your reply, then send it in Messenger.",
           "away": "Levain cannot send from here. Copy your reply, then send it in Messenger."}.get(how)
    if why:
        return f'<p class="left">{why}</p>'
    until = app.fb.reply_by(c)
    left, day = until - F.now(), "today" if F.local(until).date() == db.now().date() else "tomorrow"
    hours = round(left / 3600)
    if left < 7200:
        n = max(1, left // 60)
        return f'<p class="left soon">Reply by {F.clock(until)} {day}. {n} {"minute" if n == 1 else "minutes"} left.</p>'
    return f'<p class="left dim">You can reply until {F.clock(until)} {day}. About {hours} hours left.</p>'


def outcome(app, c, token):
    """(state, what to say about the latest press of Send)."""
    if (c.get("last") or {}).get("token") == token:
        return "ok", f'<p class="ok" role="status">Sent at {F.clock(c["last"]["at"])}.</p>'
    o = c.get("out")
    if not o or o["state"] == "slow" and o.get("until", 0) <= F.now() or o["state"] == "key" and app.fb.state["ready"] and app.fb.state["trouble"] != "expired" or o["state"] == "perm" and app.fb.state["trouble"] != "perm" or o["state"] == "off" and app.fb.state["ready"] or o["state"] == "meta" and not app.fb.state["no_send"]:
        return "", ""
    here = "Your text is still here."
    say = {"sending": ("", ""),
           "unknown": ("We do not know if this was sent", "The connection dropped. Levain is checking the chat. Please do not send it again yet."),
           "lost": ("Probably not sent", "Levain checked the chat twice and your reply is not there. Look in Messenger before you send it again."),
           "meta": ("Not sent: Meta does not let Levain reply", f"{here} Copy it, then send it in Messenger."),
           "person": ("Not sent: Facebook cannot reach this person now", f"They may have blocked the Page or closed their account. {here}"),
           "slow": ("Not sent: Facebook asked us to slow down", f"{here} Try again at about {F.clock(o.get('until') or F.now())}."),
           "key": ("Not sent: Facebook no longer accepts the key", f"{here} Connect again, then press Send."),
           "perm": ("Not sent: Facebook refused permission", f"{here} Connect again, and agree to everything Facebook asks about messages. Then press Send."),
           "off": ("Not sent: your Page is not connected", f"{here} Copy it, then send it in Messenger."),
           "left": ("We do not know if this was sent", "Look in Messenger before you send it again."),
           "net": ("Not sent: no internet", f"{here} Press Send when the internet is back."),
           "late": ("Not sent: Facebook's 24-hour limit has passed", here),
           "long": (f"Not sent: longer than {F.LONGEST:,} characters", f"{here} Make it shorter, or send it in two parts."),
           "other": ("Not sent: Facebook refused this message", f"{here} Change it and try again, or copy it and send it in Messenger.")}[o["state"]]
    more = f"<p>{go('/facebook/setup/3', 'Connect again', 'button quiet')}</p>" if o["state"] in ("key", "perm") and app.local else ""
    return o["state"], warn(say[0], say[1], more) if say[0] else ""


def reply_state(app, c, token):
    """Everything in the reply box that can change while it is open. app.js puts it on the page."""
    how = mode(app, c)
    state, told = outcome(app, c, token)
    if how == "send" and state == "late":
        how = "late"  # Facebook said so before this clock did
    if how != "send" and state in ("meta", "late") or how == "phone" and state != "ok":
        told = told if how == state else ""
    send = lambda label, cls="", off=False: f'<button type="button" id="send" class="{cls}"{" disabled" if off else ""}>{label}</button>'
    inbox = out(INBOX, "Open Messenger")
    if state in ("sending", "unknown"):
        buttons = send("Sending…" if state == "sending" else "Checking…", off=True)
    elif how != "send" and state == "left":  # the reply may have arrived, so looking comes before copying
        buttons = f'{inbox}<button type="button" id="copyreply" class="quiet">Copy reply</button>'
    elif how != "send" or state in ("meta", "other"):
        buttons = f'<button type="button" id="copyreply">Copy reply</button>{inbox}'
    elif state in ("lost", "left"):
        buttons = inbox + send("Send again", "quiet")
    else:
        buttons = send("Send") + (inbox if state == "person" else "")
    return {"mode": how, "state": state, "left": "" if how == "meta" and state == "meta" else time_left(app, c, how), "note": told, "acts": buttons, "inbox": inbox in buttons,
            "label": f"Reply to {e(c['name'])}" if how == "send" else "Write a reply to copy", "at": (c.get("out") or {}).get("at", 0),
            "next": secrets.token_hex(8) if state == "ok" else ""}


def live(app, form, local, sender):
    """A chat open on a screen says so about every 10 seconds, hands over what was typed, and hears what changed."""
    with app.lock:
        app.local, app.sender = local, sender
        c = app.fb.chats.get(form.get("chat", ""))
        if not c or not may_read(app):
            return {"v": app.fb.v}
        if "draft" in form:
            app.fb.keep_draft(c, form["draft"].replace("\r\n", "\n"))
        if "edited" in form or "draft" in form:
            app.fb.edited(c, form.get("edited", form.get("draft", "")).replace("\r\n", "\n"))
        if form.get("watching") == "1":
            app.fb.viewing[c["slug"]] = F.now()
        return {"v": app.fb.v, "reply": reply_state(app, c, form.get("token", ""))}


def quick_answers(app, con, c, opened):
    def texts(lang):
        return {"How to order": ASK[lang], "Next batch": A.next_batch(con, lang), "Loaf types": A.loaves(con, lang), **{f"Summary of #{o['id']}": summary(con, o, lang) for o in opened}}
    both, at = {k: texts(k) for k in ("en", "th")}, app.fb.state["tlang"]
    langs = "".join(f'<button type="button" data-lang="{k}"{" aria-current=true" if k == at else ""}{" lang=th" if k == "th" else ""}>{t}</button>' for k, t in (("en", "English"), ("th", "ไทย")))
    picks = "".join(f'<button type="button" class="quiet" data-quick="{k}">{k}</button>' for k in both["en"])
    return (f'<details id="qa" data-texts="{e(json.dumps(both, ensure_ascii=False))}"><summary>Quick answers</summary><p class="dim">Puts the text in the box. Nothing is sent until you press <span id="qasend">{"Send" if mode(app, c) == "send" else "Send in Messenger"}</span>.</p>'
            f'<div class="seg" role="group" aria-label="Language of quick answers">{langs}</div><div class="quick">{picks}</div></details>')


def reply_box(app, con, c, opened=(), text=None, lang=""):
    """One box for sending or copying. text: an order summary, on the page after saving."""
    token = (c.get("out") or {}).get("token") or secrets.token_hex(8)
    r, whole = reply_state(app, c, token), text is not None
    if r["state"] == "ok":
        token = secrets.token_hex(8)
        r = reply_state(app, c, token)
    if whole and r["state"] in ("sending", "unknown", "lost"):
        text = c["out"]["text"]  # the reply that is still in doubt, and nothing else, can be sent again
    label = "Order summary, you can edit it before " + ("sending" if r["mode"] == "send" else "copying") if whole else r["label"]
    big = ' class="sumtext"' if whole else ""
    lock = " readonly" if r["state"] in ("sending", "unknown") else ""
    theirs = next((m for m in reversed(c["msgs"]) if not m["me"]), None)
    return (f'<section class="reply" id="reply" aria-label="Reply" data-chat="{c["slug"]}" data-token="{token}" data-mode="{r["mode"]}" data-state="{r["state"]}"{" data-whole=1" if whole else ""} data-wrote="{hashed(theirs) if theirs else ""}">'
            f'{"" if whole else f"""<label for="box" id="rlabel">{label}</label>"""}<div id="rleft">{r["left"]}</div><div id="rwrote" role="status"></div><div id="rnote">{r["note"]}</div>'
            f'{f"""<label for="box">{label}</label>""" if whole else ""}<textarea id="box"{big}{f" lang={lang}" if lang else ""}{lock}>\n{e(text if whole else c.get("draft", ""))}</textarea>'
            f'<p class="err" id="rerr" role="alert" hidden></p><div class="acts" id="racts">{r["acts"]}</div>{"" if whole else quick_answers(app, con, c, opened)}</section>')


def live_line(app):
    s = app.fb.state
    if not s["ready"]:
        return ""
    if app.fb.slow():
        return '<span class="dim">Facebook asked us to slow down. New messages will be late, not lost.</span>'
    if s["trouble"]:
        return ""  # the top of the page says what is wrong
    return (f'<span class="dim" data-live>New messages show within about {F.LIVE} seconds.</span><span class="dim" data-paused hidden>Checking is paused because you have been away for 10 minutes.</span>'
            '<button type="button" class="quiet" data-paused data-wake hidden>Check now</button>')


def news(app, c):
    """The latest message from the customer, and the latest the shop wrote elsewhere, for the note above the box."""
    theirs = next((m for m in reversed(c["msgs"]) if not m["me"]), None)
    ours = next((m for m in reversed(c["msgs"]) if m["me"] and not m.get("sent") and not m.get("auto")), None)
    row = lambda m: [hashed(m), F.clock(m["t"])] if m else ["", ""]
    return f'<div id="news" hidden data-name="{e(c["name"])}" data-theirs="{" ".join(row(theirs))}" data-ours="{" ".join(row(ours))}"></div>'


# ---- a chat ----

def orders_side(con, opened):
    items = "".join(f'<li><strong>#{o["id"]}</strong><br>{e(O.loaves_text(O.lines(con, o["id"])))}<br><span class="dim">Delivery {short(o["delivery_date"])}{" (waiting)" if o["status"] == "waiting" else ""}</span>'
                    f'{acts(go("/orders/" + str(o["id"]), "Open order", "button quiet"))}</li>' for o in opened)
    return f'<h2>Orders in this chat</h2><ul class="orders-in">{items}</ul><p>{go("?new=1#order", "New order", "button quiet")}</p>'


def undo_note(app, c):
    u = app.fb.undo.get(c["slug"])
    if not u:
        return ""
    open_ = go(f"/orders/{u[1]}", "Open order", "button quiet") if u[1] else ""
    return f'<div class="note" role="status"><p>{e(u[0])}</p>{acts(open_, act("unmove", "Undo", "quiet"))}</div>'


def chat_page(app, con, args, form, err):
    if not may_read(app):
        return hidden_page()
    if args[0] not in app.fb.chats and args[0] in {F.slug(k) for k in F.cutoffs(con)}:
        return deleted_page()
    c, fb = get_chat(app, args[0]), app.fb
    if c["new"]:
        c["new"] = False
        fb.save_chat(c)
        set_menu(app, con)
    who, _ = about_link(con, c)
    opened = [o for o in M.of_chat(con, c["id"]) if M.is_open(o)]
    name, k, top = e(c["name"]), F.link(con, c["id"]), ""
    if k and k["cut_t"] is not None:
        gone = f"The earlier messages were deleted from this app on {short(k['cut_on'])}, {F.KEEP_DAYS} days after you marked the chat done." if k["cut_auto"] else f"You deleted the earlier messages from this app on {short(k['cut_on'])}."
        top = f'<p class="note">{gone} They are still in Messenger.</p>'
    elif c["older"]:
        top = '<p class="note">Older messages are not shown. Facebook only lets the app read the latest 20 in each chat.</p>'
    wipe = (f'<p class="wipe">{go("/chats/" + c["slug"] + "/delete", "Delete these messages", "button quiet")}</p>' if app.local
            else '<p class="dim wipe">To delete these messages from the app, open this chat on the computer running it.</p>')
    mark = act("done", "Mark as done", "quiet") if c["todo"] else act("undone", "Move to To do", "quiet")
    count = RULE_90 if c["todo"] else f"Marked done on {F.day(c['done_at'])}. The messages will be deleted from this app on {short(str(F.due(c)))}. To keep them, move the chat to To do."
    moving, asked = form.get("do") == "move", app.query.get("new") == "1"
    saving = bool(err) and not moving
    if not who or app.edit or form.get("do") in ("link", "add"):
        make = who_is(app, con, c, form, err)
    elif opened and not asked and not saving:
        make = orders_side(con, opened)
    else:
        make = chat_order(con, c, who, {} if moving else form, "" if moving else err, opened, app.query.get("for", ""))
    messenger = f'<span id="inbox"{" hidden" if reply_state(app, c, "")["inbox"] else ""}>{out(INBOX, "Open Messenger")}</span>'
    return page(c["name"], f"""<h1>{name}</h1><div id="fbconn">{connection(app, con)}</div>{undo_note(app, c)}{refused(err) if moving else ""}
<div class="seg phoneonly" role="group" aria-label="Show messages or order"><button type="button" data-tab="chat">Messages</button><button type="button" data-tab="order">{"Orders" if len(opened) > 1 else "Order"}</button></div>
<div class="pair" data-show="{"order" if saving or asked else "chat"}"><section class="talk" aria-label="Messages"><h2 class="wideonly">Messages</h2><div class="acts live"><span id="live">{live_line(app)}</span><button type="button" class="quiet phoneonly" data-write>Write a reply</button></div>{top}
<div id="msgs">{talk(app, con, c)}</div>{news(app, c)}<p class="sr" id="heard" role="status"></p>{reply_box(app, con, c, opened)}{acts(messenger, mark)}<p class="dim">{count}</p>{wipe}</section>
<section class="make" aria-label="Order">{make}</section></div>{watch(app) if fb.state["ready"] else ""}""", [CHATS, (c["name"], None)], "/orders")


def picked(c, form):
    return {m["id"] for m in c["msgs"] if not m.get("auto") and form.get("m_" + hashed(m)) == "1"}


def move_post(app, con, c, form):
    """Which order some messages belong to. Nothing in the order changes."""
    here, ids, to = f"/chats/{c['slug']}", picked(c, form), form.get("to")
    if not ids:
        raise BookError("Tick at least one message.")
    if not to:
        raise BookError("Choose where to move them.")
    if to == "new":
        app.fb.move(c, ids, M.ASK, f"Save the new order to link {'this message' if len(ids) == 1 else 'these messages'} to it.")
        return f"{here}?new=1&for={'.'.join(hashed(m) for m in c['msgs'] if m['id'] in ids)}#order"
    if to == "x":
        app.fb.move(c, ids, M.NOT, "Marked as not about an order.")
        return here
    o = next((o for o in M.of_chat(con, c["id"]) if str(o["id"]) == to), None)
    if not o:
        raise BookError("That order is no longer in this chat. Choose again.")
    app.fb.move(c, ids, o["token"], f"Linked to #{o['id']}. The order itself has not changed.", o["id"])
    return here


def chat_post(app, con, args, form):
    need_chats(app)
    c, fb, do = get_chat(app, args[0]), app.fb, form.get("do")
    here = f"/chats/{c['slug']}"
    if do == "move":
        return move_post(app, con, c, form)
    if do == "unmove":
        fb.move_back(c)
        return here
    if do in ("done", "undone"):
        fb.mark_done(c, do == "done")
        if do == "undone":
            return here
        order = about_link(con, c)[1]
        fb.flash = (f"{c['name']}'s chat is done. It comes back if they write again. If not, its messages are deleted from this app on {short(str(F.due(c)))}.", c["slug"],
                    "" if order else " <strong>No order is linked to this chat.</strong> If they asked for bread, press Undo and save the order first.")
        return "/chats"
    if do in ("link", "add"):
        if do == "link" and not form.get("use"):
            raise BookError("Choose the customer first.")
        F.set_link(con, c["id"], O.add_customer(con, form if do == "add" else {"use": form["use"]}))
        fb.undo.pop(c["slug"], None)
        return here + "#order"
    who, _ = about_link(con, c)
    if not who:
        raise BookError("Choose the customer first.")
    bakes = {r["bake_date"] for r in con.execute("SELECT bake_date FROM bake_cycle")}
    oid = O.save_order(con, who["id"], {**form, "channel": "facebook"})
    o = O.order(con, oid)
    if oid not in [x["id"] for x in M.of_chat(con, c["id"])]:  # not the second press of the same button
        F.add_order(con, c["id"], oid)
        chosen = set(form.get("for", "").split(".")) - {""}
        M.saved(c["msgs"], o["token"], {m["id"] for m in c["msgs"] if hashed(m) in chosen} if chosen else None)
        fb.undo.pop(c["slug"], None)
        fb.save_chat(c)
    bake = R.cycle(con, o["bake_cycle_id"])["bake_date"]
    fb.flash = None if bake in bakes else (f"A new bake on {long(bake)} was added for it.", None)
    return f"{here}/saved/{oid}"


def order_messages(app, con, o):
    """On an order's own page: what was written about it. Read only."""
    chat = con.execute("SELECT chat_id FROM fb_chat_order WHERE order_id=?", (o["id"],)).fetchone()
    if not chat or not may_read(app):
        return ""
    c, head = app.fb.chats.get(F.slug(chat[0])), "<h2>Messages about this order</h2>"
    if not c:
        return f'{head}<p class="card">The messages were deleted from this app. The order stays.</p>'
    if o["id"] not in [x["id"] for x in M.of_chat(con, chat[0])]:
        return ""
    msgs = "".join(bubble(app, c, m) for m in c["msgs"] if m.get("to") == o["token"])
    return (f'{head}{f"""<ul class="msgs">{msgs}</ul>""" if msgs else ""}{acts(go("/chats/" + c["slug"], "Open chat", "button quiet"))}'
            '<p class="dim">To move a message to another order, open the chat.</p>')


def saved_page(app, con, args, form, err):
    if not may_read(app):
        return hidden_page()
    c, o = get_chat(app, args[0]), Z.get_order(con, args[1])
    if o["id"] not in [x["id"] for x in M.of_chat(con, c["id"])]:
        raise NotFound
    bake, lang, name = long(R.cycle(con, o["bake_cycle_id"])["bake_date"]), app.fb.state["lang"], e(c["name"])
    extra, app.fb.flash = app.fb.flash, None
    wait = o["status"] == "waiting"
    if wait:
        top = warn("Not in the bake plan", f"There was no room in the bake on {bake}. The order is on the waiting list. The customer has not been told.")
    else:
        top = f'<p class="ok">{e(O.loaves_text(O.lines(con, o["id"])))}, for delivery on {long(o["delivery_date"])}. {e(extra[0]) if extra else f"It is in the bake on {bake}."}</p>'
    sent = next((m for m in reversed(c["msgs"]) if m.get("sent") and f"#{o['id']}\n" in m["text"] and m.get("to") == o["token"]), None)
    if sent:
        day = "" if F.local(sent["t"]).date() == db.now().date() else f"on {F.day(sent['t'])} "
        again = " Pressing Send sends another one." if mode(app, c) == "send" else ""
    told = f'<p class="ok">You already sent a summary of this order {day}at {F.clock(sent["t"])}.{again}</p>' if sent else '<p id="unsent">Nothing has been sent yet.</p>'
    return page("Order saved", f"""<h1 data-focus>Order #{o["id"]} saved{" as waiting" if wait else ""}</h1>{top}<h2>Tell {name}</h2>{told}{languages(lang, "Summary language")}
{reply_box(app, con, c, text=summary(con, o, lang), lang=lang)}<p class="dim">In Messenger, find the chat named {name}.</p>
{acts(act("done", "Mark chat as done", "quiet", f"/chats/{c['slug']}"), go("/chats", "Back to chats", "button quiet"))}<p class="dim">{RULE_90} The order stays.</p>""",
                [CHATS, (c["name"], f"/chats/{c['slug']}"), ("Order saved", None)], "/orders")


def saved_post(app, con, args, form):
    need_chats(app)
    if form.get("do") == "lang":
        app.fb.set(lang="th" if form.get("lang") == "th" else "en")
    return f"/chats/{args[0]}/saved/{int(args[1])}"


def delete_page(app, con, args, form, err):
    if not may_read(app):
        return hidden_page()
    c = get_chat(app, args[0])
    name, crumbs = e(c["name"]), [CHATS, (c["name"], f"/chats/{c['slug']}"), ("Delete messages", None)]
    if not app.local:
        return page("Delete messages", "<h1>Continue on the computer</h1><p>You can delete messages only on the computer running the app.</p>", crumbs, "/orders")
    who, o = about_link(con, c)
    first = "" if o else '<div class="flag"><strong>No order is linked to this chat</strong><p>If they asked for bread, save the order first. You cannot undo this.</p></div>'
    stays = f"The customer {e(who['name'])} and their orders stay, including the address." if who else "Your orders and customers stay as they are."
    return page("Delete messages", f"""<h1>Delete messages with {name}?</h1>{refused(err)}{first}<ul><li>The messages are deleted from this app, and the chat leaves your list.</li><li>{stays}</li>
<li>Nothing changes on Facebook. You and {name} can still see the messages in Messenger.</li><li>The app does not bring these messages back. If {name} writes again{"" if app.fb.state["ready"] else " after you reconnect"}, the chat returns with only the new messages.</li></ul>
{"<p>You cannot undo this.</p>" if o else ""}<form method="post"><input type="hidden" name="upto" value="{e(c["msgs"][-1]["id"])}">{acts("<button>Delete messages</button>", go(f"/chats/{c['slug']}", "Keep them", "button quiet"))}</form>""", crumbs, "/orders")


def delete_post(app, con, args, form):
    need_computer(app)
    c = get_chat(app, args[0])
    upto = form.get("upto", "")
    if upto not in [m["id"] for m in c["msgs"]]:
        raise BookError("This chat has changed. Look at it again, then delete its messages.")
    app.fb.delete(con, c, upto)
    app.fb.flash = (f"Messages with {c['name']} are deleted from this app.", None)
    return "/chats"
