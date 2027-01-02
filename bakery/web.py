"""Small local web server. Standard library only, so there is nothing to install."""
import ipaddress
import json
import os
import re
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from . import db, facebook_screens as B, order_screens as Z, packing_screens as K, prep_screens as W, quality as Q, questions as A, screens as V
from .db import BookError
from .facebook import Facebook

HERE = Path(__file__).parent
STATIC = {"/style.css": "text/css", "/app.js": "text/javascript",
          **{f"/fonts/b{w}.woff2": "font/woff2" for w in (500, 600, 700)}}
CHAT = r"/chats/([0-9a-f]{24})"
CYCLE, STYLE = r"/cycle/(\d{1,9})", r"([a-z]+)"
ROUTES = [(re.compile(p), get, post) for p, get, post in [
    (r"/", V.home, V.home_post),
    (CYCLE, V.cycle_page, V.cycle_post),
    (CYCLE + "/status", V.cycle_page, V.status_post),
    (CYCLE + "/delete", V.delete_page, V.delete_post),
    (CYCLE + "/orders", Z.bake_orders_page, None),
    (CYCLE + "/delivery", K.sheet_page, K.sheet_post),
    (CYCLE + r"/labels(?:/(\d{1,9}))?", K.labels_page, None),
    (CYCLE + r"/addresses(?:/(\d{1,9}))?(/plain)?", K.addresses_page, None),
    (r"(?:/cycle/(\d{1,9}))?/shop", K.shop_page, K.shop_post),
    (r"/orders", Z.orders_page, None),
    (r"/chats(?:/(done))?", B.chats_page, B.chats_post),
    (CHAT, B.chat_page, B.chat_post),
    (CHAT + "/delete", B.delete_page, B.delete_post),
    (CHAT + r"/saved/(\d{1,9})", B.saved_page, B.saved_post),
    (r"/facebook", B.settings_page, B.settings_post),
    (r"/facebook/setup/([1-5])", B.setup_page, B.setup_post),
    (r"/facebook/(?:delete|disconnect)", B.key_delete_page, B.key_delete_post),  # disconnect: links from older versions
    (r"/facebook/stop", B.stop_page, B.stop_post),
    (A.AT, A.answers_page, A.answers_post),
    (A.AT + r"/setup/([1-4])", A.guide_page, A.guide_post),
    (A.AT + "/example", A.example_page, None),
    (r"/more", V.more_page, None),
    (r"/prices", Z.prices_page, Z.prices_post),
    (r"/(orders)/new", Z.new_customer_page, Z.new_customer_post),
    (r"/(customers)/new", Z.new_customer_page, Z.new_customer_post),
    (r"/customers", Z.customers_page, None),
    (r"/customers/(\d{1,9})", Z.customer_page, Z.customer_post),
    (r"/customers/(\d{1,9})/merge", Z.merge_page, Z.merge_post),
    (r"/customers/(\d{1,9})/merge/(\d{1,9})", Z.merge_check_page, Z.merge_post),
    (r"/customers/(\d{1,9})/order", Z.new_order_page, Z.new_order_post),
    (r"/orders/(\d{1,9})", Z.order_page, Z.order_post),
    (CYCLE + "/schedule", V.schedule_page, None),
    (CYCLE + "/prep", W.prep_page, None),
    (CYCLE + "/prep/([a-z]+)", W.prep_page, W.prep_post),
    (CYCLE + "/prep/(dough)/(weigh|steps|print)", W.prep_page, W.prep_post),
    (r"/recipes/(starter)", W.starter_page, W.starter_post),
    (f"/recipes/{STYLE}", W.recipe_page, W.recipe_post),
    (CYCLE + "/quality", Q.quality_page, Q.quality_post),
    (CYCLE + r"/quality/(\d{1,9})", Q.check_page, Q.check_post),
    (CYCLE + r"/record/(b[1-4]|\d{1,9})", V.record_page, V.record_post),
    (CYCLE + r"/record/(b[1-4]|\d{1,9})/correct/([a-z0-9_]+)", V.correct_page, V.correct_post),
    (f"/history/{STYLE}", V.history_page, None),
    (r"/durations", V.durations_page, V.durations_post),
    (r"/backup", V.backup_page, V.backup_post),
    (r"/backup/done", V.restored_page, None),
    (r"/backup/restore/([A-Za-z0-9.-]+)", V.restore_page, V.restore_post)]]


MAX_TEXT, MAX_UPLOAD = 1_000_000, 80_000_000


class Form(dict):
    """Text fields, plus the bytes of any photos in .files"""
    files = ()


def read_form(body, ctype):
    """Raises ValueError when the text is not UTF-8 or the parts make no sense."""
    boundary = re.search(r'multipart/form-data;.*boundary="?([^";]+)', ctype)
    if not boundary:
        return Form(parse_qsl(body.decode("utf-8"), keep_blank_values=True, errors="strict"))
    form, files = Form(), []
    for part in (b"\r\n" + body).split(b"\r\n--" + boundary[1].encode("ascii"))[1:-1]:
        head, _, data = part.partition(b"\r\n\r\n")
        name = re.search(r'; name="([^"]*)"', head.decode("utf-8"))
        if not name:
            raise ValueError("a part has no name")
        if b"filename=" in head:
            files.append(data)
        else:
            form[name[1]] = data.decode("utf-8")
    form.files = files
    return form


def problem(title, text):
    return V.page(title, f"<h1>{title}</h1>{V.flag(text)}<p><a href='/'>Back to bakes</a></p>")


class App:
    def __init__(self, book, backups, anywhere=False):
        self.book, self.backups = book, backups
        self.edit = False  # this request asked to change saved data (?edit=1)
        self.anywhere = anywhere  # --manage-from-any-device: for a private server, where no browser is "this computer"
        self.local = False  # this request may manage Facebook: it comes from the computer running the app, or anywhere is on
        self.sender = False  # this request may send a reply. Never true with anywhere: no browser is "this computer" there
        self.query = {}
        self.lock = threading.Lock()  # one request at a time, so a restore never races a save
        self.fb = Facebook(book, self.lock)
        con = db.connect(book)
        try:
            self.fb.tidy(con)
        finally:
            con.close()

    def handle(self, method, path, form, edit=False, local=False, sender=None, query=()):
        """Returns (status, html, redirect address)."""
        for pattern, get, post in ROUTES:
            m = pattern.fullmatch(path)
            if m and (method == "GET" or post):
                break
        else:
            return 404, problem("Page not found", ""), None
        with self.lock:
            self.edit, self.local, self.query = edit, local, dict(query)
            self.sender = not self.anywhere and (local if sender is None else sender)
            self.backups.used()
            status, err, shown = 200, None, {}
            try:
                if method == "POST":
                    con = db.connect(self.book)
                    try:
                        B.set_menu(self, con)
                        where = post(self, con, m.groups(), form)
                        if post is not V.restore_post:  # that one has already closed con
                            con.commit()
                        return 303, "", where
                    except BookError as x:
                        status, err, shown = 400, str(x), form
                    finally:
                        con.close()  # anything uncommitted is rolled back
                con = db.connect(self.book)
                try:
                    B.set_menu(self, con)
                    return status, get(self, con, m.groups(), shown, err), None
                finally:
                    con.close()
            except V.NotFound:
                return 404, problem("Page not found", ""), None
            except V.NotAllowed as x:
                return 403, problem("Continue on the computer", str(x)), None
            except BookError as x:
                return 400, problem("That did not work", str(x)), None


RUN = str(time.time_ns())  # changes each time the app starts; tells the browser to refresh


def local_host(header):
    """Only localhost or a bare IP: stops other websites reaching the book through DNS tricks."""
    try:
        host = urlsplit("//" + header).hostname or ""
        return host == "localhost" or bool(ipaddress.ip_address(host))
    except ValueError:
        return False


def on_this_computer(client, header):
    """A loopback connection alone is not enough: a forwarder on this machine makes every visitor look local."""
    try:
        host = urlsplit("//" + header).hostname or ""
        return ipaddress.ip_address(client).is_loopback and (host == "localhost" or ipaddress.ip_address(host).is_loopback)
    except ValueError:
        return False


def make_server(app, host, port):
    dev = os.environ.get("BAKERY_DEV") == "1"  # set by start.py --dev

    class Handler(BaseHTTPRequestHandler):
        timeout = 30

        def reply(self, status, body, ctype="text/html", where=None, keep=False):
            if dev and ctype == "text/html":
                body += f'<script src="/dev.js" data-run="{RUN}"></script>'
            body = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(status)
            if where:
                self.send_header("Location", where)
            for k, v in (("Content-Type", ctype if ctype.startswith(("image/", "font/")) else ctype + "; charset=utf-8"), ("Content-Length", len(body)),
                         ("Cache-Control", "private, max-age=31536000, immutable" if keep else "no-store"), ("X-Content-Type-Options", "nosniff"),
                         ("X-Frame-Options", "DENY")):
                self.send_header(k, str(v))
            self.end_headers()
            self.wfile.write(body)

        def serve(self, method):
            path, host = urlsplit(self.path).path, self.headers.get("Host", "")
            if not local_host(host):
                return self.reply(403, "Open this app by its IP address or localhost.", "text/plain")
            if dev and method == "GET" and path == "/dev/run":
                return self.reply(200, RUN, "text/plain")
            if dev and method == "GET" and path == "/dev.js":
                return self.reply(200, (HERE / "dev.js").read_bytes(), "text/javascript")
            if method == "GET" and path in STATIC:
                return self.reply(200, (HERE / path[1:]).read_bytes(), STATIC[path], keep=path.startswith("/fonts/"))
            if method == "GET" and path.startswith("/photo/"):
                name = Q.PHOTO_NAME.fullmatch(path[7:])
                try:
                    data = (Q.folder(app) / name[0]).read_bytes() if name else None
                except FileNotFoundError:
                    data = None
                if data is None:
                    return self.reply(404, "This photo is not in the photos folder.", "text/plain")
                return self.reply(200, data, "image/" + name[1].replace("jpg", "jpeg"), keep=True)
            # Forwarding headers never grant anything; having one is enough to refuse.
            local = on_this_computer(self.client_address[0], host) and not any(h in self.headers for h in ("Forwarded", "X-Forwarded-For", "X-Real-Ip"))
            sender = local and not app.anywhere
            if app.anywhere:  # the visitor's address says nothing there, so a change must prove that it comes from the app's own page
                local = method == "GET" or bool(self.headers.get("Origin"))  # one from another site is refused below
            if method == "GET" and path == "/facebook/state":
                return self.reply(200, json.dumps({"v": app.fb.v, "sending": bool(app.fb.posting)}), "application/json")
            if method == "GET" and path == "/facebook/online":
                return self.reply(200, json.dumps({"ok": app.fb.online()}), "application/json")
            form = {}
            if method == "POST":
                origin = self.headers.get("Origin")
                if origin and urlsplit(origin).netloc != host:
                    return self.reply(403, "Blocked: this form came from another site.", "text/plain")
                try:
                    size = int(self.headers.get("Content-Length", 0))
                    ctype = self.headers.get("Content-Type", "")
                    if not 0 <= size <= (MAX_UPLOAD if ctype.startswith("multipart/") else MAX_TEXT):
                        return self.reply(413, "That is too much text to save at once.", "text/plain")
                    form = read_form(self.rfile.read(size), ctype)
                except ValueError:
                    return self.reply(400, "The form could not be read as UTF-8 text.", "text/plain")
            try:
                # These two wait for the internet, so they run outside the lock that everything else shares.
                if method == "POST" and path == "/facebook/key":
                    if not local:
                        return self.reply(403, "The key can be entered only on the computer running the app.", "text/plain")
                    return self.reply(200, json.dumps(B.key_answer(*app.fb.try_key(form.get("key", "")))), "application/json")
                if method == "POST" and path == "/facebook/setup/1" and form.get("do") == "next":
                    form["online"] = "1" if app.fb.online() else ""
                if method == "POST" and path == "/facebook/live":
                    return self.reply(200, json.dumps(B.live(app, form, local, sender)), "application/json")
                chat = re.fullmatch(CHAT + "/send", path)
                if method == "POST" and chat:
                    if not sender or not self.headers.get("Origin"):  # one from another site was refused above
                        return self.reply(403, "A reply can be sent only on the computer running the app.", "text/plain")
                    app.fb.send(chat[1], form.get("text", ""), form.get("token", ""))
                    return self.reply(200, json.dumps(B.live(app, {"chat": chat[1], "token": form.get("token", "")}, local, sender)), "application/json")
                query = dict(parse_qsl(urlsplit(self.path).query))
                deleting = method == "POST" and local and path in ("/facebook/delete", "/facebook/disconnect")
                if deleting:
                    app.fb.hold()
                try:
                    status, body, where = app.handle(method, path, form, query.get("edit") == "1", local, sender, query)
                finally:
                    if deleting:
                        app.fb.closing = False
            except Exception:
                traceback.print_exc()
                status, where = 500, None
                body = problem("Something broke", "Nothing was saved. The details are in the window running the app.")
            self.reply(status, body, where=where)

        def do_GET(self):
            self.serve("GET")

        def do_POST(self):
            self.serve("POST")

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer((host, port), Handler)
