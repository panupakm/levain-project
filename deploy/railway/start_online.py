"""Starts Levain on Railway: copy the book, try the upgrade on a copy, start the app, check it.

Runs inside the Railway container, so the book never leaves it. The GitHub run reads the
LEVAIN-DEPLOY lines printed here, and its log is public: print fixed words only, never
counts, names or error text.
"""
import contextlib
import http.client
import json
import os
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BOOK = Path(os.environ.get("LEVAIN_BOOK", "/data/bakery.db"))
PORT = int(os.environ.get("LEVAIN_PORT", "8020"))
WAIT = int(os.environ.get("LEVAIN_WAIT", "60"))
# --manage-from-any-device stays off: it would let any device that opens the app manage Facebook.
APP = ["app.py", "--book", str(BOOK), "--port", str(PORT), "--lan"]


class Stop(Exception):
    pass


def say(commit, word):
    print(f"LEVAIN-DEPLOY {commit} {word}", flush=True)


def read(path):
    """Number of rows in every table. Opens the book read-only."""
    with contextlib.closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=30)) as con:
        if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise sqlite3.DatabaseError("integrity check")
        names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        return {n: con.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0] for n in names}


def copy(src, dst):
    with contextlib.closing(sqlite3.connect(f"{src.resolve().as_uri()}?mode=ro", uri=True, timeout=30)) as a, \
            contextlib.closing(sqlite3.connect(dst)) as b:
        a.backup(b)


def kept(before, after):
    return all(after.get(table, -1) >= rows for table, rows in before.items())


def back_up(commit, deployment):
    """One copy per deployment, so a container that keeps restarting does not fill the volume."""
    folder = BOOK.parent / "deploy-backups"
    folder.mkdir(mode=0o700, exist_ok=True)
    name = folder / f"before-{commit[:7]}-{deployment[:8]}.db"
    if name.exists():
        read(name)
        return
    part = name.with_suffix(".part")
    part.unlink(missing_ok=True)
    copy(BOOK, part)
    if read(part) != read(BOOK):
        raise sqlite3.DatabaseError("copy differs")
    with open(part, "rb+") as f:
        os.fsync(f.fileno())
    os.replace(part, name)


def try_upgrade(before):
    """Let this version open a throwaway copy first. The real book is not touched."""
    sys.path.insert(0, str(HERE))
    from bakery import db
    with tempfile.TemporaryDirectory() as t:
        trial = Path(t) / "bakery.db"
        copy(BOOK, trial)
        db.init(trial)
        if not kept(before, read(trial)):
            raise sqlite3.DatabaseError("rows missing")


def prepare(commit, deployment):
    if not BOOK.is_file():  # a missing volume must not turn into a new, empty book
        raise Stop("FAILED-NO-BOOK")
    try:
        back_up(commit, deployment)
        before = read(BOOK)
    except Exception:
        raise Stop("FAILED-BACKUP") from None
    say(commit, "BACKUP-OK")
    try:
        try_upgrade(before)
    except Exception:
        raise Stop("FAILED-UPGRADE-TRIAL") from None
    say(commit, "UPGRADE-TRIAL-OK")
    return before


def opens():
    """Ask for the first page the way the Tailscale forwarder does, with an IP address as the host."""
    con = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    try:
        con.request("GET", "/", headers={"Host": f"100.101.102.103:{PORT}"})
        return con.getresponse().status == 200
    except (OSError, http.client.HTTPException):
        return False
    finally:
        con.close()


def check(app, before):
    end = time.monotonic() + WAIT
    while not opens():
        if app.poll() is not None or time.monotonic() > end:
            raise Stop("FAILED-PAGE")
        time.sleep(0.5)
    try:
        good = kept(before, read(BOOK))
    except sqlite3.Error:
        good = False
    if not good:
        raise Stop("FAILED-DATA")


def main():
    commit = json.loads((HERE / "build.json").read_text())["commit"]
    if os.environ.get("LEVAIN_HOLD") == "1":  # see README, Going back
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        say(commit, "HOLD")
        while True:
            time.sleep(3600)
    try:
        before = prepare(commit, os.environ.get("RAILWAY_DEPLOYMENT_ID", "local"))
    except Stop as x:
        say(commit, str(x))
        return 1
    app = subprocess.Popen([sys.executable, *APP], cwd=HERE)
    signal.signal(signal.SIGTERM, lambda *_: app.terminate())  # the app writes today's copy as it stops
    failed = []

    def watch():
        try:
            check(app, before)
            say(commit, "RUNNING")
        except Exception as x:
            failed.append(x)
            say(commit, str(x) if isinstance(x, Stop) else "FAILED-PAGE")
            app.terminate()

    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    code = app.wait()
    watcher.join(15)
    return 1 if failed else code


if __name__ == "__main__":
    sys.exit(main())
