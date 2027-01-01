"""Run the app and restart it after each finished update: python3 start.py   (same options as app.py)

An update counts as finished when it is committed, so half-made edits never run against the book."""
import signal
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMITS = HERE / ".git" / "logs" / "HEAD"  # git adds a line here on every commit


def mark():
    try:
        s = COMMITS.stat()
        return s.st_mtime_ns, s.st_size
    except OSError:
        return None  # unzipped copy without git: just runs the app


def stop(*_):
    raise KeyboardInterrupt


def main():
    for name in ("SIGTERM", "SIGHUP"):  # SIGHUP: the Terminal window was closed
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), stop)
    child = None
    try:
        while True:
            seen = mark()
            child = subprocess.Popen([sys.executable, str(HERE / "app.py"), *sys.argv[1:]],
                                     start_new_session=True)  # so Ctrl+C reaches it once, through us
            told = False
            while mark() == seen:
                if child.poll() is not None and not told:
                    print("The app stopped; the reason is above. It starts again after the next update. "
                          "Press Ctrl+C to quit.", flush=True)
                    told = True
                time.sleep(1)
            time.sleep(2)  # let the rest of the update arrive
            print("\nUpdate found. Restarting the app.", flush=True)
            if child.poll() is None:
                child.terminate()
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
