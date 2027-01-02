"""Run the app and restart it after each finished update: python3 start.py   (same options as app.py)

An update counts as finished when it is committed, so half-made edits never run against the book.

Hot reload while editing: python3 start.py --dev
Reloads the app and the browser on every saved file. Uses a practice book and the first free port from 8021."""
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMITS = HERE / ".git" / "logs" / "HEAD"  # git adds a line here on every commit


def mark(dev=False):
    if dev:
        files = [HERE / "app.py", *(HERE / "bakery").glob("*.*")]
        found = []
        for f in files:
            try:
                if f.suffix in (".py", ".css", ".js"):
                    found.append((f.name, f.stat().st_mtime_ns))
            except OSError:
                pass  # an editor is replacing the file right now
        return sorted(found)
    try:
        s = COMMITS.stat()
        return s.st_mtime_ns, s.st_size
    except OSError:
        return None  # unzipped copy without git: just runs the app


def busy(port):
    """Ask, rather than bind: macOS can let two programs bind the same port."""
    for host in ("127.0.0.1", "::1"):
        try:
            with socket.create_connection((host, port), timeout=1):
                return True
        except OSError:
            pass
    return False


def stop(*_):
    raise KeyboardInterrupt


def main():
    args, env = sys.argv[1:], dict(os.environ)
    dev = "--dev" in args
    if dev:
        port = next((p for p in range(8021, 8041) if not busy(p)), 8021)
        args = ["--port", str(port), "--book", str(HERE / "practice" / "bakery.db")] + [a for a in args if a != "--dev"]
        env["BAKERY_DEV"] = "1"
        print("Hot reload is on, with a practice book. Your real book is not used.", flush=True)
    for name in ("SIGTERM", "SIGHUP"):  # SIGHUP: the Terminal window was closed
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), stop)
    child = None
    try:
        while True:
            seen = mark(dev)
            # The window stays the app's own keyboard and screen, so Return in it still asks the app for a sign-in link.
            child = subprocess.Popen([sys.executable, str(HERE / "app.py"), *args], env=env,
                                     start_new_session=True)  # so Ctrl+C reaches it once, through us
            told = False
            while mark(dev) == seen:
                if child.poll() is not None and not told:
                    print("The app stopped; the reason is above. It starts again after the next update. "
                          "Press Ctrl+C to quit.", flush=True)
                    told = True
                time.sleep(0.3 if dev else 1)
            time.sleep(0.2 if dev else 2)  # let the rest of the update arrive
            print("\nFile saved. Reloading." if dev else "\nUpdate found. Restarting the app.", flush=True)
            if child.poll() is None:
                child.terminate()
                env["LEVAIN_RESTARTED"] = "1"  # the browser is signed in already, so it is not opened again
            child.wait()  # the app writes its backup before it exits
    except KeyboardInterrupt:
        for name in ("SIGINT", "SIGTERM", "SIGHUP"):
            if hasattr(signal, name):
                signal.signal(getattr(signal, name), signal.SIG_IGN)
        if child and child.poll() is None:
            child.terminate()
            child.wait()


if __name__ == "__main__":
    main()
