# Runbook: bakery app, Slice A (R9 backup, R1 bake log, R2 Friday schedule)

Needs Python 3.9 or newer. Nothing else to install, no internet.

## Start and stop

1. Unzip, open a terminal in the folder, run `python app.py` (on some machines `python3 app.py`).
2. Open http://localhost:8020.
3. For the phone: start with `python app.py --lan` and open the address it prints. There is no login, so anyone
   on the same Wi-Fi can open it while it runs this way.
4. Stop with Ctrl+C. Stopping writes that day's backup.

The book is `data/bakery.db`. **This is a new, separate book.** The app refuses to open an rc.5 book and does not
change it. Do not copy the rc.5 file here.

## Backup

One dated file per day used, in `data/backups/`, written after midnight or when the app stops, whichever comes
first. If the machine loses power, the copy is written at the next start. The last 14 are kept. "Before-restore"
copies are extra and are never deleted automatically.

## Restore: do this once in the rehearsal

On screen: **Backup → Restore…**, read both columns of counts, tick the box, **Replace book**. The next screen shows
the counts again; they must equal the "This copy" column.

By hand, if the app will not start:

1. Stop the app.
2. Move `data/bakery.db` somewhere safe.
3. Copy the chosen `data/backups/bakery-YYYY-MM-DD.db` to `data/bakery.db`.
4. Run `python app.py --counts --book data/backups/bakery-YYYY-MM-DD.db`, then `python app.py --counts`.
   The two lists must match. Orders and customers show "not in this book": they live in rc.5.
5. Start the app.

## Rules the developer had to choose

- A cycle becomes past, and append-only, when the Sunday after the bake ends. Filling a blank later is allowed
  and leaves a timestamped note.
- "Complete" means every field except levain times, issues and feedback.
- Unaccounted = good loaves − sold − kept at home.
- The data model has one coil-fold column but country coils twice: step 4 is in `coil_fold_at`, step 5 in `fold2_at`.
- `stage_duration` has extra `wait_*` rows. Values labelled "placeholder" were not in the requirements.
- Fewer than four batches keep the same clock times per batch number.

## Tests

`python -m unittest discover -s tests`
