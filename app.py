"""Start the bakery app: python app.py   (phone access: python app.py --lan)"""
import argparse
import errno
import signal
import socket
import sys
import threading
from pathlib import Path

from bakery import __version__, db
from bakery.backup import Backups
from bakery.web import App, make_server


def lan_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.168.255.255", 1))  # picks a network interface; sends nothing
            return s.getsockname()[0]
        except OSError:
            return "this computer's IP address"


def stop(*_):
    raise KeyboardInterrupt


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--book", type=Path, default=Path(__file__).parent / "data" / "bakery.db")
    p.add_argument("--port", type=int, default=8020)
    p.add_argument("--lan", action="store_true", help="let phones on the same Wi-Fi open it")
    p.add_argument("--manage-from-any-device", action="store_true", help="private server only: any device that can open the app may connect "
                   "or disconnect Facebook and delete chats")
    p.add_argument("--counts", action="store_true", help="print the book's row counts and exit")
    a = p.parse_args()
    book = a.book.resolve()
    try:
        if a.counts:
            if not book.exists():
                sys.exit(f"No book at {book}")
            db.check_book(book)
            for k, v in db.counts(book).items():
                print(f"{k}: {'not in this book' if v is None else v}")
            return
        db.init(book)
        backups = Backups(book)
        backups.rollover()
    except db.BookError as x:
        sys.exit(str(x))

    app = App(book, backups, a.manage_from_any_device)
    try:
        server = make_server(app, "0.0.0.0" if a.lan else "127.0.0.1", a.port)
    except OSError as x:
        if x.errno != errno.EADDRINUSE:
            raise
        sys.exit(f"Port {a.port} is already in use. If this app is open in another window, use that one. "
                 f"Otherwise add another port, for example: --port {a.port + 10}")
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
    print(f"Bakery {__version__}, book: {book}\nOn this computer: http://localhost:{a.port}", flush=True)
    if a.lan:
        print(f"On your phone:    http://{lan_ip()}:{a.port}\nAnyone on this Wi-Fi can open it.", flush=True)
    print("Press Ctrl+C to stop. Stopping writes today's backup.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        done.set()
        app.fb.stopping = True
        app.fb.wake.set()
        server.server_close()
        with app.lock:
            backups.close()


if __name__ == "__main__":
    main()
