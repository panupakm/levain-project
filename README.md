# Sourdough shop

Local web app for the bakery: backup and restore (R9), bake log (R1), Friday schedule (R2),
a preparation sheet with recipes and actual weights, and customers and orders.
Python 3.9 or newer, standard library only.

    python3 app.py            # opens in your browser, already signed in
    python3 start.py          # same, and restarts by itself after each committed update
    python3 start.py --dev    # hot reload for editing: practice book; open the address it prints
    python3 app.py --private-address https://NAME:8443   # also for your phone, through Tailscale Serve and with a PIN
    python3 -m unittest discover -s tests

This is a separate app with its own book, `data/bakery.db`. It does not open or change an rc.5 book.
The `data/` folder is never committed, so back it up using the app's Backup page.

- `app.py`: start command
- `bakery/`: the app
- `tests/`: automated tests
- `RUNBOOK.md`: daily use, backup and restore
- `docs/requirements-v4.md`: requirements
- `verdicts/`: one file per release, never edited

Orders and customers were added in 2.7.0. Prices and delivery fees were added in 2.8.0, bike delivery and the fee rule by number of loaves in 2.9.0. Bike fees entered later and a status for each bake cycle were added in 2.10.0. Not built yet: R3, R5, R7, zones and who has paid. Schedule times marked `~` are placeholders until `recipes/process-v1-thu-sat.md` is supplied.
