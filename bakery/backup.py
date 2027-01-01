"""R9: daily copies, last 14 kept, and whole-book restore."""
import os
import re
import sqlite3
from datetime import date

from . import db
from .db import BookError

KEEP = 14
DAILY = re.compile(r"bakery-\d{4}-\d{2}-\d{2}\.db")


class Backups:
    def __init__(self, book):
        self.book = book
        self.dir = book.parent / "backups"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.marker = book.parent / "last-used.txt"  # outside the book, so a restore cannot rewind it

    def _copy(self, src, dst):
        tmp = dst.with_name(dst.name + ".tmp")
        tmp.unlink(missing_ok=True)
        a, b = sqlite3.connect(src), sqlite3.connect(tmp)
        try:
            a.backup(b)
        finally:
            a.close()
            b.close()
        db.check_book(tmp)
        os.replace(tmp, dst)

    def daily(self):
        """Newest first."""
        return sorted((p for p in self.dir.iterdir() if DAILY.fullmatch(p.name)), reverse=True)

    def write(self, day):
        self._copy(self.book, self.dir / f"bakery-{day}.db")
        for old in self.daily()[KEEP:]:
            old.unlink()

    def _pending(self):
        try:
            return date.fromisoformat(self.marker.read_text().strip())
        except (FileNotFoundError, ValueError):
            return None

    def rollover(self):
        """After midnight (or at the next start), copy the last day the app was used."""
        day = self._pending()
        if day and day < db.now().date():
            self.write(day)
            self.marker.unlink()

    def used(self):
        self.rollover()
        self.marker.write_text(str(db.now().date()))

    def close(self):
        """Normal shutdown: copy today now, in case the machine stays off."""
        self.rollover()
        if self._pending():
            self.write(self._pending())
            self.marker.unlink()

    def before_delete(self, bake_date):
        """A copy of the whole book from just before a bake is deleted."""
        name = f"before-delete-{bake_date}-{db.now():%Y-%m-%d-%H%M%S}.db"
        self._copy(self.book, self.dir / name)
        return name

    def find(self, name):
        for p in self.dir.glob("*.db"):
            if p.name == name:
                return p
        raise BookError("That backup does not exist.")

    def restore(self, name):
        """Replace the book. The current one is kept as a before-restore copy."""
        src = self.find(name)
        db.check_book(src)
        safety = self.dir / f"before-restore-{db.now():%Y-%m-%d-%H%M%S}.db"
        self._copy(self.book, safety)
        self._copy(src, self.book)
        if db.counts(src) != db.counts(self.book):
            raise BookError(f"Counts differ after the restore. The previous book is in {safety.name}.")
        db.migrate(self.book, keep_copy=False)  # the copy may come from an older version
