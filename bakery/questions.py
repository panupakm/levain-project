"""The questions customers can tap in Messenger. Meta shows them and sends the answers; the app only writes the texts to copy."""
from datetime import date

from . import db, facebook as F, orders as O
from .db import STYLE_NAME, BookError
from .screens import e, flag, page

# The owner approved the wording on 2027-01-02, but not putting the questions where customers see them.
# Until he says yes, the guide stops after step 1 and nothing asks him to update Meta.
MAY_GO_LIVE = False
HOLD = ("Do not add these in Meta yet", "Once they are on, any customer could see them. For now, you can only check the answers here.")

# Customer-facing wording, approved by the owner 2027-01-02. Change it only with his approval.
NAMES = ("Order sourdough", "Next batch", "Loaf types")
QUESTIONS = ("สั่งซาวโดว์ · Order sourdough", "รอบหน้าอบวันไหน · When is the next batch?", "มีขนมปังอะไรบ้าง · What loaves do you have?")
ORDER = ("พิมพ์บอกเราได้เลยค่ะ\n1. ขนมปังอะไร กี่ก้อน\n2. วันที่ต้องการรับ\n3. รับเอง หรือให้ส่ง (ขอที่อยู่และเบอร์โทร)\nเราจะตอบยืนยันให้ค่ะ\n\n"
         "Just tell us:\n1. Which loaves, and how many\n2. The day you want them\n3. Pick up, or delivery (address and phone number)\nWe will reply to confirm.")
NO_BAKE = {"th": "ยังไม่ได้กำหนดรอบหน้าค่ะ ส่งข้อความไว้ได้เลย เราจะแจ้งให้ทราบค่ะ", "en": "The next batch is not set yet. Send us a message and we will tell you."}
LOAF_TH = {"country": "คันทรีโลฟ", "cranberry": "แครนเบอร์รี", "multigrain": "มัลติเกรน", "cheese": "มิกซ์ชีส"}
DAY_TH = ("จันทร์", "อังคาร", "พุธ", "พฤหัสบดี", "ศุกร์", "เสาร์", "อาทิตย์")
MONTH_TH = ("มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน", "กรกฎาคม", "สิงหาคม", "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม")

INBOX = "https://business.facebook.com/latest/inbox"
STEPS = ("Check the answers", "Open Meta", "Add the three questions", "Try it")
AT = "/facebook/questions"
EMPTY = {"step": 1, "ticks": [], "answers": [], "on": [], "next": None}


def english(d):
    return f"{d:%A} {d.day} {d:%B}"


def thai(d):
    return f"วัน{DAY_TH[d.weekday()]}ที่ {d.day} {MONTH_TH[d.month - 1]}"


def next_bake(con):
    """The first bake whose plan is still open, as a date."""
    return next((date.fromisoformat(c["bake_date"]) for c in O.open_bakes(con) if not O.locked(c)), None)


def next_batch(con, lang):
    d = next_bake(con)
    if not d:
        return NO_BAKE[lang]
    end = O.lock_at(d)
    if lang == "th":
        return f"รอบหน้า: {thai(d)}ค่ะ\nสั่งได้ถึง{thai(end.date())} {end:%H:%M} น."
    return f"Next batch: {english(d)}.\nOrder by {english(end.date())}, {end:%H:%M}."


def loaves(con, lang):
    price = O.loaf_prices(con)
    if lang == "th":
        return "\n".join(f"{LOAF_TH[s]}: {price[s]} บาท" for s in STYLE_NAME) + "\n\nราคาต่อก้อน ไม่รวมค่าส่งค่ะ"
    return "\n".join(f"{n}: {price[s]} THB" for s, n in STYLE_NAME.items()) + "\n\nPrice per loaf, without delivery."


def answers(con):
    """The three answers as they should stand in Meta now."""
    price = O.loaf_prices(con)
    both = "\n".join(f"{LOAF_TH[s]} · {n}: {price[s]}" for s, n in STYLE_NAME.items())
    return [ORDER, f"{next_batch(con, 'th')}\n\n{next_batch(con, 'en')}",
            f"{both}\n\nราคาต่อก้อน (บาท) ไม่รวมค่าส่งค่ะ\nPrice per loaf in THB, without delivery."]


def told(app):
    return {**EMPTY, **(app.fb.state["faq"] or {})}


def is_set(app):
    return len(told(app)["answers"]) == 3


def why_old(app, con, i):
    """One sentence on what Meta still sends, and one on what is true now."""
    if i != 1:
        return "Meta keeps sending the old answer until you replace it.", ""
    was, d = told(app)["next"], next_bake(con)
    old = (f"Meta keeps sending the old date, {english(date.fromisoformat(was))}, until you replace it." if was
           else "Meta keeps saying that the next batch is not set, until you replace it.")
    return old, f"The next batch is {english(d)}." if d else "No bake is open for orders now."


def reminder(app, con):
    """On Orders and Chats, when an answer differs from the one last marked as updated in Meta."""
    if not MAY_GO_LIVE or not is_set(app):
        return ""
    old = [i for i, (was, now) in enumerate(zip(told(app)["answers"], answers(con))) if was != now]
    out = ""
    for i in old:
        out += (f'<div class="note"><p><strong>Update the {("order", "next-batch", "loaf-types")[i]} answer in Meta</strong></p><p>{" ".join(why_old(app, con, i)).strip()}</p>'
                f'<p><a class="button quiet" href="{AT}">Update it</a></p></div>')
    return out


def hold():
    return "" if MAY_GO_LIVE else f'<div class="note"><p><strong>{HOLD[0]}</strong></p><p>{HOLD[1]}</p></div>'


def out(label="Open Meta"):
    return f'<a class="button quiet" href="{INBOX}" target="_blank" rel="noopener">{label} ↗<span class="sr"> (opens in a new tab)</span></a>'


def copy(box, label, done="Copied", cls="quiet"):
    return f'<button type="button" class="{cls}" data-copy="{box}" data-done="{done}">{label}</button>'


def crumbs(*more):
    return [("More", "/more"), ("Facebook Page", "/facebook"), ("Questions in Messenger", AT if more else None), *more]


def answers_page(app, con, args, form, err):
    now = answers(con)
    if not is_set(app):
        items = "".join(f"<li>{q}</li>" for q in QUESTIONS)
        if MAY_GO_LIVE:
            about, start = "<p>You add them in Meta once. It has four steps, and you can stop and come back.</p>", f'<a class="button" href="{AT}/setup/{told(app)["step"]}">Set them up</a>'
        else:
            about, start = hold(), f'<a class="button quiet" href="{AT}/setup/1">Check the answers</a>'
        return page("Questions in Messenger", f"""<h1>Questions in Messenger</h1><p>{"New" if MAY_GO_LIVE else "Once they are in Meta, new"} customers can tap a question and get the answer at once, even when Levain is off.</p><ul>{items}</ul>
{about}<p class="acts">{start}<a class="button quiet" href="{AT}/example">See an example</a></p>""", crumbs(), "/facebook")
    t, body = told(app), ""
    for i, name in enumerate(NAMES):
        stale = MAY_GO_LIVE and t["answers"][i] != now[i]
        top = (f'<div class="flag" role="alert"><strong>Out of date in Meta</strong><p>{why_old(app, con, i)[0]} Replace it with this answer:</p></div>' if stale
               else f'<p class="ok">Up to date when you last copied it, {F.day(t["on"][i])}.</p>')
        end = ('<p class="dim">In Meta: Automations, then Frequently asked questions, then Edit.</p>'
               f'<form method="post"><input type="hidden" name="i" value="{i}"><input type="hidden" name="text" value="{e(now[i])}"><button class="quiet" name="do" value="updated">I have updated it in Meta</button></form>') if stale else ""
        body += f'<section class="card"><h2>{name}</h2>{top}<div class="ans" id="a{i}">{e(now[i])}</div><p class="acts">{copy(f"a{i}", "Copy answer", cls="" if stale else "quiet")}{out() if stale else ""}</p>{end}</section>'
    return page("Questions in Messenger", f"""<h1>Questions in Messenger</h1><p>Meta sends these answers. Levain cannot change them or see them, so when an answer changes, you copy it to Meta.</p>{hold()}{flag(err)}{body}
<p><a class="button quiet" href="{AT}/setup/1">Show the setup steps again</a></p>""", crumbs(), "/facebook")


def clean(text):
    return text.replace("\r\n", "\n")  # a form sends its line ends this way


def answers_post(app, con, args, form):
    i, t = form.get("i"), told(app)
    if form.get("do") == "updated" and is_set(app) and i in ("0", "1", "2"):
        i = int(i)
        if clean(form.get("text", "")) != answers(con)[i]:
            raise BookError("This answer has just changed. Copy it again, then press the button.")
        t["answers"][i], t["on"][i] = answers(con)[i], F.now()
        if i == 1:
            d = next_bake(con)
            t["next"] = d and str(d)
        app.fb.set(faq=t)
    return AT


def guide_page(app, con, args, form, err):
    n, t = int(args[0]), told(app)
    if n > 1 and not MAY_GO_LIVE:
        n = 1
    shop, now = e((app.fb.state["page"] or {}).get("name") or "your Page"), answers(con)
    error = f'<p class="err" role="alert">{e(err)}</p>' if err else ""
    if n == 1:
        cards = "".join(f'<section class="card"><h2>{q}</h2><div class="ans">{e(a)}</div></section>' for q, a in zip(QUESTIONS, now))
        body = f'<p>These come from your bakes and prices in Levain.</p>{cards}<p class="dim">Wrong date or price? Change it in Bakes or Prices and fees first.</p>{hold()}'
    elif n == 2:
        body = f"""<p>Use a computer if you can. The phone app looks different.</p><ol class="how"><li>Open Meta's inbox and sign in. {out()}</li><li>Choose <strong>{shop}</strong> at the top left.</li>
<li>Choose <strong>Automations</strong>.</li><li>Choose <strong>Create automation</strong>.</li><li>Choose <strong>Frequently asked questions</strong>.</li><li>Choose <strong>Create automation</strong> again.</li></ol>
<p class="note">Keep Meta Business Agent off. Turning it on pauses these answers.</p>"""
    elif n == 3:
        ticks = form.keys() if err else t["ticks"]
        cards = "".join(f'<section class="card"><h2>{i + 1}. {NAMES[i]}</h2><p id="q{i}">{q}</p><div class="ans" id="a{i}">{e(a)}</div><p class="acts">{copy(f"q{i}", "Copy question", "Question copied")}{copy(f"a{i}", "Copy answer", "Answer copied")}</p>'
                        f'<label class="tickrow"><input type="checkbox" name="t{i}" value="1" form="guide"{" checked" if f"t{i}" in ticks else ""}><span>Added in Meta</span></label>'
                        f'<input type="hidden" name="a{i}" value="{e(a)}" form="guide"></section>' for i, (q, a) in enumerate(zip(QUESTIONS, now)))
        body = f"<p>Copy each question and its answer into Meta. Tick it when it is there.</p>{cards}<p>Then save in Meta, and check that the automation is <strong>on</strong>.</p>{error}"
    else:
        body = f"""<ol class="how"><li>Wait a few minutes. Meta can take that long.</li><li>Use a Facebook account that has never written to {shop}.</li><li>Open the Page, then <strong>Message</strong>.</li>
<li>Tap each question and read the answer.</li></ol><p><a class="button quiet" href="{AT}/example">See what it should look like</a></p><p class="dim">Customers who have written before may not see the questions.</p>"""
    if not MAY_GO_LIVE:
        return page("Questions in Messenger", f'<h1>{STEPS[0]}</h1>{body}<p class="acts"><a class="button quiet" href="{AT}">Back</a></p>', crumbs(("Check the answers", None)), "/facebook")
    bar = "".join(f'<li class="{"here" if i + 1 == n else "past" if i < n else ""}"></li>' for i in range(4))
    next_ = f'<button name="do" value="next">{"It works" if n == 4 else "Continue"}</button>'
    back = f'<a class="button quiet" href="{AT}/setup/{n - 1}">Back</a>' if n > 1 else ""
    return page("Questions in Messenger", f"""<p class="dim">Step {n} of 4</p><ol class="prog" aria-hidden="true">{bar}</ol><h1>{STEPS[n - 1]}</h1>{body}
<form method="post" id="guide"><p class="acts">{next_}{back}<button class="quiet" name="do" value="later">Finish later</button></p></form>""", crumbs(("Setup", None)), "/facebook")


def guide_post(app, con, args, form):
    n, t = int(args[0]), told(app)
    if not MAY_GO_LIVE:
        return AT
    if n == 3:
        t["ticks"] = [f"t{i}" for i in range(3) if form.get(f"t{i}") == "1"]
        app.fb.set(faq=t)
    if form.get("do") != "next":
        t["step"] = n
        app.fb.set(faq=t)
        return AT
    if n == 3:
        if len(t["ticks"]) < 3:
            raise BookError("Add and tick all three first, or choose Finish later.")
        d = next_bake(con)
        t["copied"] = [clean(form.get(f"a{i}", "")) for i in range(3)]  # what the page showed, which is what was copied
        t["next"] = d and str(d)
    if n == 4:
        if not t.get("copied"):
            return f"{AT}/setup/3"
        t.update(answers=t.pop("copied"), on=[F.now()] * 3, step=1)
        app.fb.set(faq=t)
        return AT
    t["step"] = n + 1
    app.fb.set(faq=t)
    return f"{AT}/setup/{n + 1}"


def example_page(app, con, args, form, err):
    shop = e((app.fb.state["page"] or {}).get("name") or "Your Page")
    shown = "".join(f'<div data-tapped="{i}" hidden><p class="me">{q}</p><p class="sh">{e(a)}</p></div>' for i, (q, a) in enumerate(zip(QUESTIONS, answers(con))))
    taps = "".join(f'<button type="button" class="q" data-tap="{i}">{q}</button>' for i, q in enumerate(QUESTIONS))
    return page("Example", f"""<h1>What a new customer sees</h1><p>Tap a question. This is only an example; Messenger looks a little different.</p>
<div class="ms"><b>{shop}</b><div role="status">{shown}</div>{taps}</div>""", crumbs(("Example", None)), "/facebook")
