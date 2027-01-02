"""Put a copy from /data/deploy-backups back as the book. Run only while LEVAIN_HOLD=1 (see README).

    python put_back.py before-abc1234-1234abcd.db
"""
import os
import sys
import time

from start_online import BOOK, copy, read

if os.environ.get("LEVAIN_HOLD") != "1":
    sys.exit("Levain is running. Set LEVAIN_HOLD=1 first.")
folder = BOOK.parent / "deploy-backups"
names = sorted(p.name for p in folder.glob("before-*.db"))
if len(sys.argv) != 2 or sys.argv[1] not in names:
    sys.exit("Name one copy:\n" + "\n".join(names))
source = folder / sys.argv[1]
wanted = read(source)
safety = folder / f"replaced-{time.strftime('%Y-%m-%d-%H%M%S')}.db"
copy(BOOK, safety)
copy(source, BOOK)
if read(BOOK) != wanted:
    sys.exit(f"The book does not match the copy. The replaced book is in {safety.name}.")
print(f"Done. The replaced book is in {safety.name}.")
