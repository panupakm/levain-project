"""The lock and the PIN: what a locked phone and a signed-out browser show, and More > Phone. Wording follows design/lock."""
from . import facebook as F
from .access import OPEN_HOURS
from .db import BookError
from .screens import NotAllowed, e, page

MORE, HOME = ("More", "/more"), ("Phone", "/phone")
STEPS = ("Before you start", "Turn on the private address", "Check it on your phone", "Set your PIN")
OWN = '<p class="note">Type your PIN only in your own browser. Never put it in a chat or on a bot\'s screen.</p>'


def bare(body, script=""):
    """A page without the menu. It says nothing about the book, not even that the asked page exists."""
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><title>Levain</title>
<link rel="stylesheet" href="/style.css">{script}
<body class="bare"><main><div class="gate">{body}</div></main></body></html>"""


def warn(title, text, more="", at="", hidden=False):
    return f'<div class="flag" role="alert"{at}{" hidden" if hidden else ""}><strong>{title}</strong>{f"<p>{text}</p>" if text else ""}{more}</div>'


# ---- the computer, in a browser that is not signed in ----

SIGNED_OUT = {
    "out": ("This browser is not signed in", "Nothing is lost. This happens in a new browser, in a private window, or after clearing your browsing data."),
    "used": ("This sign-in link no longer works", "Each link works once, for 10 minutes. It also stops working when a newer link is made or Levain restarts."),
    "post": ("Not saved: this browser is not signed in", "Sign in from a new tab. Then come back to this tab, go back one page and save again.")}


def signed_out(why):
    title, text = SIGNED_OUT[why]
    return bare(f"""<h1>{title}</h1><p>{text}</p><h2>How to sign in</h2>
<ol class="how"><li>On the computer running Levain, find the window Levain runs in. It is a Terminal window with plain text.</li>
<li>Click in it and press <strong>Return</strong>. It shows a new sign-in link.</li><li>Copy the link and open it in this browser within 10 minutes.</li></ol>
<p>Or stop Levain and start it again. It opens in your usual browser, already signed in.</p>""")


# ---- a phone ----

def pin_field(name, label, hint="", err="", auto="off"):
    return (f'<div class="field"><label for="{name}">{label}</label>{f"""<small id="h-{name}">{hint}</small>""" if hint else ""}'
            f'<input class="pin" id="{name}" name="{name}" type="password" inputmode="numeric" maxlength="6" autocomplete="{auto}"'
            f' aria-describedby="h-{name} e-{name}"{" aria-invalid=true" if err else ""}><p class="err" id="e-{name}"{"" if err else " hidden"}>{err}</p></div>')


FORGOT = '<button type="button" class="quiet" data-forgot>Forgot PIN</button>'
# lock.js shows and hides the parts of it.
GATE = f"""<div id="g-locked"><h1 tabindex="-1">Levain is locked</h1><p class="ok" role="status" id="g-said" hidden>Locked on this phone.</p>
{warn("Not recorded", "Levain locked before you pressed Done. Unlock, then press Done again.", at=' id="g-done"', hidden=True)}
<p class="note" id="g-kept" hidden>What you typed is kept on this page. It was not saved or sent. Keep this page open.</p>
{warn("Too many wrong tries", 'Try again at <span id="g-until"></span>. This applies to every phone. Phones already unlocked stay unlocked. Levain still works on the computer.', f"<p>{FORGOT}</p>", ' id="g-wait"', True)}
{warn("Could not reach Levain", "Check that Tailscale is on, and that the computer is on and awake. Then try again.", at=' id="g-net"', hidden=True)}
<form id="g-form" method="post">{pin_field("pin", "PIN", "6 digits")}<p class="acts"><button>Unlock</button>{FORGOT}</p></form></div>
<div id="g-forgot" hidden><h1 tabindex="-1">Forgot PIN</h1><p>You can set a new one. Your orders, chats and Facebook connection stay.</p>
<ol class="how"><li>On the computer running Levain, open More, then Phone.</li><li>Choose Set a new PIN.</li><li>Come back here and unlock with it.</li></ol>
<p class="acts"><button type="button" class="quiet" data-back>Back</button></p></div>"""
SCRIPT = '<script src="/lock.js" defer></script>'


def locked():
    return bare(GATE, SCRIPT)


def no_pin():
    return bare("""<h1>The private address works</h1><p class="ok">This phone has reached Levain on your computer.</p>
<ol class="how"><li>Save this page to your phone's home screen now. Always open Levain from there.</li>
<li>Go back to the computer and set your PIN. Levain stays closed on this phone until you do.</li></ol>""", SCRIPT)


def with_gate(html, left):
    """An unlocked page carries its own lock, so that it can close without losing what was typed."""
    return (html.replace('<script src="/app.js" defer>', f'<script src="/lock.js" defer data-left="{left:.0f}"></script><script src="/app.js" defer>', 1)
            .replace("</main></html>", f'</main><dialog id="gate" aria-label="Levain is locked"><div class="gate">{GATE}</div></dialog></html>', 1))


LOCK = '<form method="post" action="/lock"><button class="quiet">Lock</button></form>'


def lock_bar(app):
    return f'<div class="lockbar"><p class="dim">Unlocked. Locks after {OPEN_HOURS} hours.</p>{LOCK}</div>' if app.phone else ""


# ---- More > Phone ----

def local_copy(app):
    if app.anywhere:
        raise NotAllowed("This page is only for the copy on your own computer.")


def computer_only(app):
    local_copy(app)
    if not app.local:
        raise NotAllowed("You can do this only on the computer running Levain.")


def notice(app):
    """Once, on the computer, after the update that brought the lock."""
    if not app.local or app.anywhere or not app.access.s["notice"]:
        return ""
    return """<div class="card"><h2>Levain is now locked</h2><p>This browser is signed in, so nothing changes here. Your phone can no longer open Levain at the Wi-Fi address. Your old shortcut will show an error from the phone's browser. Set up your phone to use Levain there again.</p>
<form method="post" action="/phone"><p class="acts"><a class="button" href="/phone/setup/1">Set up my phone</a><button name="do" value="seen" class="quiet">Not now</button></p></form></div>"""


NO_ADDRESS = warn("Levain does not have its private address yet", "Follow step 2 of the setup, then start Levain again.")


def phone_page(app, con, args, form, err):
    local_copy(app)
    a, top = app.access, "<h1>Phone</h1>"
    if not app.local:
        return page("Phone", f"{top}<p>To set a new PIN, open More, then Phone on the computer running Levain.</p>{LOCK if app.phone else ''}", [MORE, ("Phone", None)], "/phone")
    if not a.has_pin:
        return page("Phone", f"""{top}<p>Your phone cannot open Levain yet. To use it there, you need Tailscale on your phone and a PIN.</p>
<p class="acts"><a class="button" href="/phone/setup/{a.s["step"]}">Set up my phone</a></p>""", [MORE, ("Phone", None)], "/phone")
    saved = '<p class="ok" role="status">PIN saved. Every phone is now locked.</p>' if app.query.get("saved") else ""
    where = (f'<p>Your phone opens Levain at this private address and asks for your PIN before it shows anything:<br><span class="addr">{e(a.address)}</span></p>' if a.address else NO_ADDRESS)
    return page("Phone", f"""{top}{saved}{where}<h2>PIN</h2><p>Not needed on this computer.</p><p>Lost your phone? Set a new PIN. It locks every phone at once.</p>
<p class="acts"><a class="button quiet" href="/phone/pin">Set a new PIN</a><a class="button quiet" href="/phone/setup/1">Show the setup steps</a></p>
<h2>If your phone cannot open Levain</h2><ul class="how"><li>Turn on Tailscale on your phone and on this computer.</li><li>Keep this computer on and awake, with Levain running.</li>
<li>Open Levain from the shortcut on your home screen, not from an old bookmark.</li><li>If your phone shows a security warning, stop. Do not continue past it.</li></ul>""", [MORE, ("Phone", None)], "/phone")


def phone_post(app, con, args, form):
    computer_only(app)
    if form.get("do") == "seen":
        app.access.set(notice=False)
    return "/"


def pin_form(app, err, cancel=""):
    """What was typed is never written back into the page."""
    err = err or ""
    second = err.startswith("The two")
    stay = "<p>Saving locks every phone. Your orders, chats and Facebook connection stay.</p>" if app.access.has_pin else ""
    return (f'<form method="post">{pin_field("p1", "New PIN", "Use 6 digits. Not one repeated digit, and not a run like 123456.", "" if second else e(err), "new-password")}'
            f'{pin_field("p2", "New PIN again", "", e(err) if second else "", "new-password")}'
            f'<label class="show"><input type="checkbox" data-show><span>Show what I type</span></label>{stay}<p class="acts"><button name="do" value="pin">Save PIN</button>{cancel}</p></form>')


def pin_page(app, con, args, form, err):
    computer_only(app)
    title = "Set a new PIN" if app.access.has_pin else "Set a PIN"
    cancel = '<a class="button quiet" href="/phone">Cancel</a>'
    return page(title, f"<h1>{title}</h1>{OWN}{pin_form(app, err, cancel)}", [MORE, HOME, ("PIN", None)], "/phone")


def save_pin(app, form):
    app.access.set_pin(form.get("p1", "").strip(), form.get("p2", "").strip())


def pin_post(app, con, args, form):
    computer_only(app)
    save_pin(app, form)
    return "/phone?saved=1"


# ---- Set up my phone ----

def step_1(app, err):
    return """<p>This lets you use Levain on your phone: bakes, orders, chats and replies.</p><ul class="how"><li>You need Tailscale on this computer and on your phone, with the same account.</li>
<li>This computer must be on and awake, with Levain running, whenever you use your phone.</li><li>Your computer's Tailscale name will appear in a public list. That gives nobody access.</li></ul>
<p>Would you rather not? Use Levain on this computer only.</p>"""


def step_2(app, err):
    # A placeholder on purpose: the real steps go in after they have been tried on his devices.
    return """<ol class="how"><li>In Tailscale's website, turn on HTTPS certificates.</li><li>Add the access rule that lets your phone reach this computer.</li><li>Run the start command on this computer, once.</li></ol>
<p class="dim">[The exact steps and command go here after they have been tried on your devices.]</p>"""


def step_3(app, err):
    a = app.access
    if not a.address:
        return NO_ADDRESS
    if a.seen:
        now = f'<p class="ok" role="status">Opened from another device at {F.stamp(int(a.seen), True)}. It works.</p>'
    else:
        now = ("""<div class="flag" role="alert"><strong>Nothing has opened it yet</strong><ul><li>Is Tailscale on, on both devices?</li><li>Does the address match, including https and the number at the end?</li>
<li>If your phone shows a security warning, stop. Do not continue past it.</li></ul></div>""" if app.query.get("check") else '<p role="status">Waiting for your phone to open it.</p>')
        now += '<p data-phonecheck><a class="button quiet" href="/phone/setup/3?check=1">Check now</a></p>'
    return f"""<ol class="how"><li>Turn on Tailscale on your phone.</li><li>Open this address in your phone's browser. Type it exactly:<br><span class="addr">{e(a.address)}</span></li>
<li>When your phone says “The private address works”, save that page to its home screen. Then come back here.</li></ol>{now}"""


def step_4(app, err):
    return f"<p>You set it here, on this computer. Your phone asks for it before it shows anything.</p>{OWN}{pin_form(app, err)}"


def setup_page(app, con, args, form, err):
    computer_only(app)
    n, done = int(args[0]), app.query.get("saved")
    if n == 4 and not app.access.seen and not app.access.has_pin:
        n = 3
    crumbs = [MORE, HOME, ("Setup", None)]
    bar = "".join(f'<li class="{"here" if i == n else "past" if i < n else ""}"></li>' for i in range(1, 5))
    top = f'<p class="dim">Step {n} of 4</p><ol class="prog" aria-hidden="true">{bar}</ol><h1 data-focus>{STEPS[n - 1]}</h1>'
    if n == 4 and done and app.access.has_pin:
        return page("Set up my phone", top + """<p class="ok" role="status">PIN saved.</p><p>On your phone, open Levain from the home screen and unlock with your PIN.</p>
<p class="acts"><a class="button" href="/phone">Finish</a></p>""", crumbs, "/phone")
    body = (step_1, step_2, step_3, step_4)[n - 1](app, err)
    wrong = f'<p class="err" role="alert">{e(err)}</p>' if err and n < 4 else ""
    on = '<button name="do" value="next">Continue</button>' if n < 4 and not (n == 3 and not app.access.address) else ""
    back = f'<a class="button quiet" href="/phone/setup/{n - 1}">Back</a>' if n > 1 else ""
    return page("Set up my phone", f"""{top}{body}{wrong}<form method="post"><p class="acts">{on}{back}<button name="do" value="later" class="quiet">Finish later</button></p></form>""", crumbs, "/phone")


def setup_post(app, con, args, form):
    computer_only(app)
    a, n, do = app.access, int(args[0]), form.get("do")
    if do == "later":
        a.set(step=n)
        return "/phone"
    if n == 4 and (a.seen or a.has_pin):
        save_pin(app, form)
        a.set(step=1)
        return "/phone/setup/4?saved=1"
    if n >= 3 and not a.seen:
        raise BookError("Open the address on your phone first, or choose Finish later.")
    a.set(step=n + 1)
    return f"/phone/setup/{n + 1}"
