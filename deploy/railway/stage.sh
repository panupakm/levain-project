#!/bin/bash
# Build the upload folder from one exact commit: stage.sh <commit> <new folder>
# Only committed code goes in.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
SHA=$(git rev-parse --verify "$1^{commit}"); OUT=$2
[ ! -e "$OUT" ] || { echo "$OUT already exists" >&2; exit 1; }
mkdir -p "$OUT"
git archive "$SHA" app.py bakery | tar -x -C "$OUT"
git archive "$SHA:deploy/railway" Dockerfile start_online.py put_back.py | tar -x -C "$OUT"
printf '{"commit": "%s"}\n' "$SHA" > "$OUT/build.json"
