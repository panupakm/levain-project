"""Start Levain: python3 app.py   It opens in the browser, already signed in. For a phone: More > Phone."""
import argparse
import errno
import os
import select
import signal
import sys
import threading
import webbrowser
from pathlib import Path

from bakery import __version__, db
from bakery.access import private_address
from bakery.backup import Backups
from bakery.web import App, make_server


STARTED = """
Levain should now be open in your browser, already signed in.
Keep this window open while you use Levain.

Levain didn't open, or need to sign in another browser?
Press Return here.
To stop Levain, press Ctrl+C."""
RESTARTED = """
Levain has restarted. Browsers that were signed in stay signed in.
Phones need the PIN again.
To sign in another browser, press Return here.
To stop Levain, press Ctrl+C."""
NO_WIFI = """
Phones no longer open Levain over Wi-Fi, so --lan does nothing.
They now use the private address: in Levain, open More, then Phone."""
NO_IPV6 = """
WARNING: do not connect Facebook to this copy of Levain.
This computer has no IPv6, so Levain has to use the address 127.0.0.1.
Previews from your bots may use it too, and could then use your sign-in.
If Facebook is already connected, disconnect it. Then tell the engineer."""
LINK = """
{}

{}

It works once, for 10 minutes. Press Return for a new link;
this one then stops working.
Do not share the link or send it to a bot."""


def say(text):
    print(text, flush=True)


def in_a_window():
    """A link is shown only where he can read it: never into a file, a pipe or a background service."""
    try:
        return sys.stdin.isatty() and sys.stdout.isatty()
    except (AttributeError, ValueError):
        return False


def returns(done, press):
    """Calls press each time Return is pressed in this window. Nothing else can ask for a link."""
    while not done.is_set():
        try:
            if select.select([sys.stdin], [], [], 1)[0]:
                typed = os.read(sys.stdin.fileno(), 1024)  # not readline, which could still hold on to the window when the app stops
                press() if b"\n" in typed else done.wait(1)
        except (OSError, ValueError):  # the window is gone
            return


def stop(*_):
    raise KeyboardInterrupt


def welcome(app, port, done):
    """Opens his browser signed in, then waits for Return."""
    if os.environ.get("LEVAIN_RESTARTED") == "1":  # start.py sets it after an update: the browser is still signed in
        say(RESTARTED)
    else:
        link = app.access.new_link(port)
        try:
            opened = webbrowser.open(link)
        except Exception:
            opened = False
        say(STARTED if opened else LINK.format("Levain is running, but your browser did not open.\nOpen this link in your browser:", link))
    returns(done, lambda: say(LINK.format("Open this link in the browser you want to sign in:", app.access.new_link(port))))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--book", type=Path, default=Path(__file__).parent / "data" / "bakery.db")
    p.add_argument("--port", type=int, default=8020)
    p.add_argument("--lan", action="store_true", help="private server only, with the next option: listen on the network. Without it, this does nothing: phones use the private address")
    p.add_argument("--manage-from-any-device", action="store_true", help="private server only: any device that can open the app may connect "
                   "or disconnect Facebook and delete chats")
    p.add_argument("--private-address", type=private_address, metavar="https://NAME:PORT", help="the HTTPS address that Tailscale Serve gives this computer. "
                   "Phones open Levain there with the PIN. Off by default")
    p.add_argument("--private-port", type=int, default=8420, help="the port on this computer that Tailscale Serve points to (default 8420). Used only with --private-address")
    p.add_argument("--counts", action="store_true", help="print the book's row counts and exit")
    a = p.parse_args()
    book, server_mode = a.book.resolve(), a.manage_from_any_device
    if server_mode and a.private_address:
        p.error("--private-address is for the copy on your own computer, not with --manage-from-any-device")
    if a.private_port == a.port:
        p.error("--private-port must differ from --port")
    try:
        if a.counts:
            if not book.exists():
                sys.exit(f"No book at {book}")
            db.check_book(book)
            for k, v in db.counts(book).items():
                print(f"{k}: {'not in this book' if v is None else v}")
            return
        updated = book.exists()
        db.init(book)
        backups = Backups(book)
        backups.rollover()
    except db.BookError as x:
        sys.exit(str(x))

    app = App(book, backups, server_mode, a.private_address, updated)
    servers = []

    def listen(host, port, private=False):
        try:
            servers.append(make_server(app, host, port, private))
            return True
        except OSError as x:
            if x.errno in (errno.EADDRNOTAVAIL, errno.EAFNOSUPPORT) and ":" in host:
                return False  # this computer has no IPv6
            if x.errno != errno.EADDRINUSE:
                raise
        other = "--private-port" if private else "--port"
        sys.exit(f"Port {port} is already in use. If this app is open in another window, use that one. "
                 f"Otherwise add another port, for example: {other} {port + 10}")

    if server_mode:
        listen("0.0.0.0" if a.lan else "127.0.0.1", a.port)
    else:  # never on the Wi-Fi
        listen("127.0.0.1", a.port)
        if not listen("::1", a.port):
            app.access.name = "127.0.0.1"
        if a.private_address:
            listen("127.0.0.1", a.private_port, True)
    done = threading.Event()

    def nightly():
        while not done.wait(30):
            with app.lock:
                try:
                    backups.rollover()
                except Exception as x:
                    print(f"BACKUP FAILED, will retry: {x}", file=sys.stderr, flush=True)

    threading.Thread(target=nightly, daemon=True).start()
    app.fb.start()
    signal.signal(signal.SIGTERM, stop)
    for other in servers[1:]:
        threading.Thread(target=other.serve_forever, daemon=True).start()
    if server_mode:
        say(f"Bakery {__version__}, book: {book}\nOn this computer: http://localhost:{a.port}\nAny device that can reach this server can open it.")
        say("Press Ctrl+C to stop. Stopping writes today's backup.")
    else:
        say(f"Levain {__version__}, book: {book}")
        if a.lan:
            say(NO_WIFI)
        if app.access.name == "127.0.0.1":
            say(NO_IPV6)
        if in_a_window():
            threading.Thread(target=welcome, args=(app, a.port, done), daemon=True).start()
        else:
            say("To sign in a browser, start Levain in a Terminal window.")
    try:
        servers[0].serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        done.set()
        app.fb.stopping = True
        app.fb.wake.set()
        for x in servers:
            x.server_close()
        with app.lock:
            backups.close()


if __name__ == "__main__":
    main()
