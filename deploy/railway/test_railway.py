"""Tests for the Railway start and deploy scripts, with made-up books and a stand-in for Railway.

    python3 -m unittest discover -s deploy/railway
"""
import contextlib
import http.server
import json
import os
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SHA = "a" * 40
sys.path.insert(0, str(ROOT))
from bakery import db  # noqa: E402

FAKE_APP = """
import http.server, sys
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(%d); self.end_headers()
http.server.HTTPServer(("127.0.0.1", int(sys.argv[sys.argv.index("--port") + 1])), H).serve_forever()
"""


def sql(path, *statements):
    with contextlib.closing(sqlite3.connect(path)) as con:
        rows = [con.execute(s).fetchall() for s in statements]
        con.commit()
        return rows[-1]


class Start(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.app, self.data = Path(t.name) / "app", Path(t.name) / "data"
        self.app.mkdir()
        self.data.mkdir()
        for source in (HERE / "start_online.py", HERE / "put_back.py", ROOT / "app.py"):
            (self.app / source.name).write_bytes(source.read_bytes())
        (self.app / "bakery").symlink_to(ROOT / "bakery")
        (self.app / "build.json").write_text(json.dumps({"commit": SHA}))
        self.book = self.data / "bakery.db"
        db.init(self.book)
        sql(self.book, "CREATE TABLE made_up (name TEXT)", "INSERT INTO made_up VALUES ('Secret Somchai')")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.env = {**os.environ, "LEVAIN_BOOK": str(self.book), "LEVAIN_PORT": str(port), "LEVAIN_WAIT": "20",
                    "RAILWAY_DEPLOYMENT_ID": "12345678-x", "PYTHONUNBUFFERED": "1"}

    def run_until(self, word=None, **env):
        """Start it and, at the given word, stop it the way Railway does. Returns its words, output and exit code."""
        p = subprocess.Popen([sys.executable, "start_online.py"], cwd=self.app, env={**self.env, **env},
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        timer = threading.Timer(60, p.terminate)
        timer.start()
        out = []
        for line in p.stdout:
            out.append(line)
            if line.split() == ["LEVAIN-DEPLOY", SHA, word]:
                p.send_signal(signal.SIGTERM)
        p.stdout.close()
        code = p.wait()
        timer.cancel()
        return [x.split()[2] for x in out if x.startswith("LEVAIN-DEPLOY")], "".join(out), code

    def copies(self):
        return sorted((self.data / "deploy-backups").glob("*"))

    def rows(self, path):
        return sql(path, "SELECT name FROM made_up")

    def test_good_start_keeps_a_copy_and_says_nothing_private(self):
        words, out, _ = self.run_until("RUNNING")
        self.assertEqual(words, ["BACKUP-OK", "UPGRADE-TRIAL-OK", "RUNNING"], out)
        self.assertEqual(self.rows(self.copies()[0]), [("Secret Somchai",)])
        self.assertNotIn("Somchai", out)
        self.run_until("RUNNING")  # a restart of the same deployment adds no second copy
        self.assertEqual(len(self.copies()), 1)

    def test_missing_book_is_never_replaced_by_an_empty_one(self):
        self.book.unlink()
        words, _, code = self.run_until()
        self.assertEqual((words, code), (["FAILED-NO-BOOK"], 1))
        self.assertFalse(self.book.exists())

    def test_damaged_book_is_not_started(self):
        self.book.write_bytes(b"not a book" * 500)
        before = self.book.read_bytes()
        words, _, code = self.run_until()
        self.assertEqual((words, code), (["FAILED-BACKUP"], 1))
        self.assertEqual(self.book.read_bytes(), before)

    def test_book_from_a_newer_version_is_not_started(self):
        sql(self.book, f"PRAGMA user_version = {db.VERSION + 1}")
        before = self.book.read_bytes()
        words, _, code = self.run_until()
        self.assertEqual((words, code), (["BACKUP-OK", "FAILED-UPGRADE-TRIAL"], 1))
        self.assertEqual(self.book.read_bytes(), before)

    def test_version_that_refuses_the_private_address_is_stopped(self):
        (self.app / "app.py").write_text(FAKE_APP % 403)
        words, _, code = self.run_until(LEVAIN_WAIT="2")
        self.assertEqual((words[-1], code), ("FAILED-PAGE", 1))

    def test_lost_records_are_noticed(self):
        (self.app / "app.py").write_text(
            f"import sqlite3\nc = sqlite3.connect({str(self.book)!r})\nc.execute('DELETE FROM made_up')\nc.commit()\n" + FAKE_APP % 200)
        words, _, code = self.run_until()
        self.assertEqual((words[-1], code), ("FAILED-DATA", 1))

    def test_hold_then_put_back(self):
        self.run_until("RUNNING")
        sql(self.book, "DELETE FROM made_up")
        put = [sys.executable, "put_back.py", self.copies()[0].name]
        refused = subprocess.run(put, cwd=self.app, env=self.env, capture_output=True)
        self.assertEqual((refused.returncode, self.rows(self.book)), (1, []))
        self.assertEqual(self.run_until("HOLD", LEVAIN_HOLD="1")[0], ["HOLD"])
        r = subprocess.run(put, cwd=self.app, env={**self.env, "LEVAIN_HOLD": "1"}, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.rows(self.book), [("Secret Somchai",)])

    def test_start_options(self):
        text = (HERE / "start_online.py").read_text()
        self.assertIn('APP = ["app.py", "--book", str(BOOK), "--port", str(PORT), "--lan"]', text)


class Deploy(unittest.TestCase):
    def go(self, status, words, token_ok=True, upload=True):
        class Railway(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                q = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["query"]
                if "projectToken" in q:
                    d = {"data": {"projectToken": {"projectId": "p"}}} if token_ok else {"errors": [{"message": "no"}]}
                elif "deploymentLogs" in q:
                    d = {"data": {"deploymentLogs": [{"message": m, "timestamp": str(i)} for i, m in enumerate(words)]}}
                else:
                    d = {"data": {"deployment": {"status": status}}}
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(d).encode())

            def log_message(self, *_):
                pass
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Railway)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / "build.json").write_text(json.dumps({"commit": SHA}))
            (t / "railway").write_text("#!/bin/sh\ntouch uploaded\necho '%s'\n" % ('{"deploymentId": "d1"}' if upload else "token-abc"))
            (t / "railway").chmod(0o755)
            r = subprocess.run([sys.executable, str(HERE / "deploy.py"), str(t)], capture_output=True, text=True, timeout=30,
                               env={**os.environ, "PATH": f"{t}:{os.environ['PATH']}", "RAILWAY_API": f"http://127.0.0.1:{srv.server_port}",
                                    "RAILWAY_TOKEN": "token-abc", "RAILWAY_SERVICE_ID": "s", "LEVAIN_PAUSE": "0.05", "LEVAIN_LIMIT": "1"})
            uploaded = (t / "uploaded").exists()
        srv.shutdown()
        srv.server_close()
        out = r.stdout + r.stderr
        self.assertNotIn("token-abc", out)
        self.assertNotIn("Somchai", out)
        return r.returncode, out, uploaded

    def line(self, word, sha=SHA):
        return f"LEVAIN-DEPLOY {sha} {word}"

    def test_success_needs_this_commit_running(self):
        self.assertEqual(self.go("SUCCESS", ["Somchai", self.line("BACKUP-OK"), self.line("RUNNING")])[0], 0)
        self.assertEqual(self.go("SUCCESS", [self.line("RUNNING", "b" * 40)])[0], 1)
        self.assertEqual(self.go("SUCCESS", [])[0], 1)

    def test_failures(self):
        for word in ("FAILED-NO-BOOK", "FAILED-BACKUP", "FAILED-UPGRADE-TRIAL", "FAILED-PAGE", "FAILED-DATA", "HOLD"):
            code, out, _ = self.go("SUCCESS", [self.line(word)])
            self.assertEqual(code, 1)
            self.assertIn("STOPPED", out)
        self.assertEqual(self.go("FAILED", [])[0], 1)
        self.assertEqual(self.go("SUCCESS", [], upload=False)[0], 1)

    def test_bad_token_uploads_nothing(self):
        code, _, uploaded = self.go("SUCCESS", [], token_ok=False)
        self.assertEqual((code, uploaded), (1, False))


if __name__ == "__main__":
    unittest.main()
