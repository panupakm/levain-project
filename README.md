# Sourdough shop

Local web app for the bakery: backup and restore (R9), bake log (R1), Friday schedule (R2),
and a preparation sheet with recipes and actual weights.
Python 3.9 or newer, standard library only.

    python3 app.py            # then open http://localhost:8020
    python3 start.py          # same, and restarts by itself after each committed update
    python3 start.py --dev    # hot reload for editing: practice book; open the address it prints
    python3 app.py --lan      # also reachable from a phone on the same Wi-Fi; there is no login
    python3 -m unittest discover -s tests

This is a separate app with its own book, `data/bakery.db`. It does not open or change an rc.5 book.
The `data/` folder is never committed, so back it up using the app's Backup page.

- `app.py`: start command
- `bakery/`: the app
- `tests/`: automated tests
- `RUNBOOK.md`: daily use, backup and restore
- `docs/requirements-v4.md`: requirements
- `verdicts/`: one file per release, never edited

Not built yet: R3 to R8. Schedule times marked `~` are placeholders until `recipes/process-v1-thu-sat.md` is supplied.
