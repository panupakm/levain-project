"""Upload one staged folder to Railway and wait for start_online.py's verdict. Runs on GitHub.

    RAILWAY_TOKEN=... RAILWAY_SERVICE_ID=... python3 deploy.py <folder>

The log is public: Railway's own output is never printed, only the fixed words below.
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

API = os.environ.get("RAILWAY_API", "https://backboard.railway.com/graphql/v2")
PAUSE = float(os.environ.get("LEVAIN_PAUSE", "10"))
LIMIT = float(os.environ.get("LEVAIN_LIMIT", "1200"))
BACK = "Read Going back in deploy/railway/README.md."
SAFE = "The book was not changed, but Levain is not running. " + BACK
WORDS = {
    "FAILED-NO-BOOK": "No book was found on the volume, so Levain was not started. " + BACK,
    "FAILED-BACKUP": "The book could not be backed up, so Levain was not started. " + SAFE,
    "FAILED-UPGRADE-TRIAL": "This version could not open a copy of the book, so Levain was not started. " + SAFE,
    "FAILED-PAGE": "Levain's first page did not open, so it was stopped. The book may have been upgraded. " + BACK,
    "FAILED-DATA": "The book is damaged or has fewer records, so Levain was stopped. " + BACK,
    "HOLD": "LEVAIN_HOLD is on, so Levain was not started. Remove that variable on Railway.",
}
GOOD = {
    "BACKUP-OK": "The book was backed up, and the copy was checked.",
    "UPGRADE-TRIAL-OK": "This version opened a copy of the book with no records missing.",
}
DEAD = {"FAILED", "CRASHED", "REMOVED", "REMOVING", "SKIPPED"}


def ask(query, **variables):
    r = urllib.request.Request(API, json.dumps({"query": query, "variables": variables}).encode(),
                               {"Content-Type": "application/json", "User-Agent": "levain-deploy",
                                "Project-Access-Token": os.environ["RAILWAY_TOKEN"]})
    with urllib.request.urlopen(r, timeout=30) as reply:
        data = json.load(reply)
    if data.get("errors") or not data.get("data"):
        raise ValueError("Railway refused the question")
    return data["data"]


def upload(folder, commit):
    unknown = "No deployment number came back from Railway. Look there before trying again: a deploy may have started."
    try:
        r = subprocess.run(["railway", "up", "--service", os.environ["RAILWAY_SERVICE_ID"], "--detach", "--json",
                            "--message", f"GitHub {commit[:7]}"],
                           cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=300)
    except subprocess.TimeoutExpired:
        sys.exit(unknown)
    for text in [r.stdout, *r.stdout.splitlines()]:
        try:
            return json.loads(text)["deploymentId"]
        except (ValueError, KeyError, TypeError):
            pass
    sys.exit(unknown)


def words(deployment, commit):
    """What start_online.py has said for this commit, oldest first."""
    logs = ask('query($d: String!) { deploymentLogs(deploymentId: $d, filter: "LEVAIN-DEPLOY", limit: 500) { message timestamp } }',
               d=deployment)["deploymentLogs"]
    said = [x["message"].split() for x in sorted(logs, key=lambda x: x["timestamp"])]
    return [x[2] for x in said if len(x) == 3 and x[:2] == ["LEVAIN-DEPLOY", commit]]


def main():
    folder = Path(sys.argv[1])
    commit = json.loads((folder / "build.json").read_text())["commit"]
    try:
        ask("query { projectToken { projectId environmentId } }")
    except Exception:
        sys.exit("Railway did not accept the token. Nothing was deployed.")
    deployment = upload(folder, commit)
    print(f"Uploaded {commit[:7]}.", flush=True)
    end, shown, status = time.monotonic() + LIMIT, set(), None
    while time.monotonic() < end:
        try:
            now = ask("query($d: String!) { deployment(id: $d) { status } }", d=deployment)["deployment"]["status"]
            said = words(deployment, commit)
        except Exception:  # a hiccup while asking says nothing about the deploy
            time.sleep(PAUSE)
            continue
        if now != status:
            status = now
            print(f"Railway says: {status}", flush=True)
        for word, text in GOOD.items():
            if word in said and word not in shown:
                shown.add(word)
                print(text, flush=True)
        bad = next((w for w in said if w in WORDS), None)
        if bad:
            sys.exit("STOPPED: " + WORDS[bad])
        if status in DEAD:
            sys.exit(f"STOPPED: the deployment is {status}. Look at it on Railway. " + BACK)
        if status == "SUCCESS" and "RUNNING" in said:
            print(f"Done: {commit} is running, its first page opens, and no records are missing from the book.")
            return
        time.sleep(PAUSE)
    sys.exit("STOPPED: no clear answer in time. The deploy may still be running. Look at it on Railway before trying again.")


if __name__ == "__main__":
    main()
