# Runbook: bakery app (backup, bake log, Friday schedule, preparation sheet)

Needs Python 3.9 or newer. Nothing else to install, no internet.

## Start and stop

1. Unzip, open a terminal in the folder, run `python app.py` (on some machines `python3 app.py`).
2. Open http://localhost:8020.
3. For the phone: start with `python app.py --lan` and open the address it prints. There is no login, so anyone
   on the same Wi-Fi can open it while it runs this way.
4. Stop with Ctrl+C. Stopping writes that day's backup.

The book is `data/bakery.db`. **This is a new, separate book.** The app refuses to open an rc.5 book and does not
change it. Do not copy the rc.5 file here.

## Start with automatic restarts

Run `python3 start.py` instead of `python app.py`. It takes the same options and restarts the app after each
committed update. Keep the window open; Ctrl+C stops both. Never run two copies on the same book.

## Hot reload while editing the code

`python3 start.py --dev`, then open the address it prints: http://localhost:8021,
or the next free port if another program uses that one. Every saved .py, .css or .js file in the app reloads the app and the
browser page. It uses its own book in `practice/`, so it can run beside the real app on port 8020.
If a page has typed text, it shows a Refresh button instead of reloading. Changes to `start.py` itself need a manual restart.

## Preparation sheet

1. Add a cycle, enter the style and loaves for each container, **Save and show preparation**.
2. The sheet has three days: Preparation (Thursday), Dough (Friday), Bake (Saturday). It opens on the current one;
   a new day starts at 06:00, because Friday's session runs past midnight.
3. Tick a row if you used the guide weight, or type the weight you used. Each change saves by itself.
4. Guide weight = grams per loaf on the **Recipes** page x loaves in that container. From 100 g it is rounded to 1 g,
   below that to 0.1 g.
5. If the plan or recipe changes after you weighed something, the row keeps your weight and asks for a new check.
6. After the Sunday following the bake, the sheet is read-only.

### Dough day steps

1. Each container has its own list of steps. Press **Done** when a step is finished. The time is recorded, and the
   container's next steps move: next start = real finish + the planned wait.
2. Ticked late? Type the real time under **Finished**, such as 1905. Clear it to undo the step.
3. If two containers fall due together, the one due first goes first and the other follows it.
4. **Next up** shows what comes next in every container. A warning appears if the last dough passes 02:30.
5. Walnut, pecan and sesame for multi-grain are weighed and baked on the Dough day. Each multi-grain container has its
   own baking task, due before its Inclusions step. That time moves with the steps.
6. Waits and working times come from the **Durations** page. The original Friday plan stays as it was.

## Upgrading from 2.0.0-sliceA.1

Stop the app and start it again. The first start saves `data/backups/before-upgrade-....db`, then adds the recipe and
preparation tables. Cycles, plans and bake logs are kept. Version 2.0.0-sliceA.1 must not be used on the upgraded book.

## Backup

One dated file per day used, in `data/backups/`, written after midnight or when the app stops, whichever comes
first. If the machine loses power, the copy is written at the next start. The last 14 are kept. "Before-restore"
and "before-upgrade" copies are extra and are never deleted automatically.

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

- Flour, water, salt and starter per loaf come from requirements section 4, rule 7. Cranberries, seeds, nuts, cheeses and
  herbs are the owner's weights of 2027-01-01, per loaf, weighed before soaking or baking.
- Stiff starter: 2 bread flour : 1 water : 1 levain, plus a 5% buffer on what the doughs need. Each weight is rounded up to
  1 g. Change the parts or the buffer on **Recipes > Stiff starter**. The levain to have ready is the levain in that mix; it
  does not include any kept back for the next refresh.
- Flour, salt and inclusions are weighed on Thursday; starter and water on Friday. Each can be moved on Recipes.

## Tests

`python -m unittest discover -s tests`
