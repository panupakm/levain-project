# Runbook: bakery app (backup, bake log, Friday schedule, preparation sheet)

Needs Python 3.9 or newer. Nothing else to install, no internet.

## Start and stop

1. Unzip, open a terminal in the folder, run `python app.py` (on some machines `python3 app.py`).
   Use a Terminal window: only there can the app show a sign-in link.
2. It opens in your usual browser, already signed in, at http://[::1]:8020. Old bookmarks to localhost go there by themselves.
   For another browser, press Return in that window and open the link it shows. A link works once, for 10 minutes.
   If the window warns that this computer has no IPv6, do not connect Facebook: Levain then uses 127.0.0.1, which bot previews may share.
3. Stop with Ctrl+C. Stopping writes that day's backup.

## The lock, and your phone

1. Every page needs a signed-in browser, also on this computer. The browser stays signed in after a restart.
2. The app never listens on the Wi-Fi. `--lan` does nothing any more, except on a private server.
3. A phone opens it only through Tailscale Serve, at one HTTPS address, and needs the PIN to see anything. Start with
   `--private-address https://NAME:8443`; Serve must point to port 8420 on this computer (`--private-port` changes it), **never to 8020**.
   Then follow **More > Phone > Set up my phone**.
4. The PIN is set only on the computer. A phone stays unlocked for up to 12 hours. Lock, a new PIN or a restart locks it sooner.
   After 5 wrong tries, unlocking stops for 15 minutes, then for an hour after each 5 more. A new PIN on the computer ends the wait.
5. `data/access/` holds scrambled forms (hashes) of the PIN and the sign-ins, never the PIN itself. Keep it out of backups and never share it. If it is deleted, sign
   in again from the window and set a new PIN. Whoever can change the files of the app or `data/` gets round the lock.
6. Older versions open the same book, but without any lock.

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

1. Add a bake, enter the style and loaves for each container, **Save and show preparation**.
2. The sheet has three days: Preparation (Thursday), Dough (Friday), Bake (Saturday). It opens on the current one;
   a new day starts at 06:00, because Friday's session runs past midnight.
3. Tick a row if you used the guide weight, or type the weight you used. Each change saves by itself.
4. Guide weight = grams per loaf on **More > Recipes** x loaves in that container. From 100 g it is rounded to 1 g,
   below that to 0.1 g.
5. If the plan or recipe changes after you weighed something, the row keeps your weight and asks for a new check.
6. After the Sunday following the bake, the sheet is read-only.

### Dough day steps

1. The Dough day has three tabs. **Now** shows one job with one **Done** button, the next three jobs, the whole night and the
   tasks to do alongside. **Weigh** has the weights. **All steps** has every step for each container.
2. Press **Done** when the job is finished. The time is recorded, and the container's next steps move: next start = real
   finish + the planned wait. **Undo** stays below the job until the next **Done** or until you
   dismiss it, and puts back exactly what was there.
3. Finished earlier? Use **Finished at another time** on Now, or type the time under **Finished** in All steps, such as 1905.
   Clear it there to undo an older step. While a job is late, the finish time is shown as if you finished it now. If two containers fall due together, the one due first goes first.
4. "Not saved" keeps the job on screen and shows when you pressed Done. If another phone already finished the step, the first
   time is kept. A warning appears if the last dough passes 02:30.
5. Walnut, pecan and sesame for multi-grain are weighed and baked on the Dough day. Each multi-grain container has its
   own baking task, due before its Inclusions step. That time moves with the steps.
6. Waits and working times come from **More > Step times**. The original Friday plan stays as it was.

7. Dough °C, room °C and problems or notes are typed under each container's steps. There is no separate bake log.

### Bake day

1. **Baking** tab: tick the preheat when the oven goes on; the first load is due when the preheat ends. Each load is taken out
   of the fridge, then baked. Later times follow from the real ones. Loads are filled in container order.
2. Temperature, preheat time, loaves per load and minutes per load are on **Step times > Bake day**.
3. **Quality check** tab: one entry per loaf, with its container, scores, weight, notes and up to 10 photos. The loaf count (good,
   reject, sold, kept) is below it. **History** shows photos, notes and figures of the last three bakes side by side.
4. Photos are shrunk to 2000 px and saved in `data/photos/`. **They are not inside the daily copies: copy that folder too.** A
   removed photo leaves the screen, but its file stays so that an older copy of the book still works.
5. After the Sunday following the bake, entries stay as they are; notes and photos can still be added. Other recorded values
   can be corrected with a note from the bake page.
6. An earlier bake can be entered afterwards: add the bake, enter the plan once, then open each container.

## Status of a bake

Shown on **Bakes**, **Orders** and the bake's own page: Not started, Preparation, Dough mixing, Baking, Delivery, Completed.
It is the furthest day with something ticked. **Delivery** starts when the last load is ticked out of the oven. **Completed**
comes by itself once the Sunday after the bake and the last delivery date have passed; the app does not know whether an order
was really handed over. **Change status** on the bake's page moves it ahead by hand, for example to Completed on the same day.

## Changing saved data

Saved orders, customers, plans, prices, step times, recipes, the shop address, checked loaves, loaf counts and bake records open read-only. Press **Edit** to
change them, then save, or **Cancel** to leave them as they were. On the preparation and packing sheets each saved value locks by itself and its
row gets an **Edit** button; boxes that are still empty stay open. New entries are open from the start.

## Deleting a bake

Open the bake, then **Delete this bake…**. The page lists what goes with it; if it has orders, a box must be ticked to delete those too. To
keep an order, move it to another bake first. Customers stay. A "before-delete" copy of the whole book is saved first; restoring it from
**More > Backup** brings the bake back but also undoes everything entered since. Photo files stay in the photos folder.

## Orders and customers

1. **Orders > Add order**: pick the customer or add a new one, then enter where the order came from (LINE, FB Messenger, direct),
   delivery date, loaves, and delivery: pick up at home, delivery at location, bike (Lalamove, Grab, LINE MAN), Flash, J&T or another carrier. Orders are typed
   in, also when they come from a Facebook chat (see below).
2. Choose the **Bake** from the list, or **Create a new bake** and its Saturday; a new bake is added when the order is saved. Then tap the
   **Delivery date**, the day the customer gets the bread: the bake Saturday or one of the six days after it. The calendar marks the
   preparation, dough and bake days. Changing the bake clears the delivery date, so it is always chosen on purpose.
3. Containers fill by themselves: first one that already holds that loaf, then an empty one. Loaves already in a plan made by hand
   are used first. Cancelling takes out only loaves that orders put in.
4. Rule: one loaf type per container, up to 8, so 32 at most. An order that does not fit is not saved unless **Save as waiting** is
   pressed; it is then kept outside the plan. Above 24 ordered or 26 planned there is a warning only.
5. From Thursday 18:00 orders no longer change the plan. An order is then accepted only if the plan has spare loaves of that type.
6. One person, one record: a phone number can belong to one customer only. The same name, LINE name or Facebook name asks first.
   Two records of one person are joined with **Combine with another record** on the customer page.
   Search on **Customers**, **Add order** and **Combine** finds people by name, phone, LINE name or Facebook name.
7. The bake's **Orders** page lists orders by delivery type and can be printed.
8. **More > Prices and fees** holds the price of one loaf and the delivery fee rule, in whole THB: 1 to 2 loaves 50, each
   further loaf +15, counted over all loaf types. Pick up is free. Bike orders show **Fee pending** until the fare
   is entered on the order, and the bake total leaves it out. Every other delivery type uses the rule. A fee can be changed on
   one order. Saved orders keep their prices and fee when the list changes; a loaf type added to an old order later gets the
   current price.
9. Upgrading to 2.9.0: orders without a fee get the rule's fee, fees already saved are kept, and the old fee per delivery type
   is dropped. Upgrading to 2.10.0 keeps every saved fee, including on bike orders; clear the box to make one pending.

## Orders from Facebook

The app can show your Page's Messenger chats next to the order form. It sends a reply only when you press Send, and you save every order.
It is optional, and nothing is contacted until you set it up.

1. **More > Facebook Page > Start setup**, on the computer running the app. Five steps: check, create an app at Meta, paste the
   Page key, test with a real customer's message, choose chats. **Finish later** keeps your place; **Stop setup** ends it.
2. New messages appear under **Orders > Chats**. The app checks when it starts, every 5 minutes while it runs, and on **Check now**.
   Facebook lets it read only the latest 20 messages of a chat.
3. Open a chat, choose the customer once, then fill in the order. Nothing is filled in from the message. After saving, send or copy
   the English or Thai summary. **Mark as done** when you have replied; a new message brings it back.
4. **Deleting.** **Delete these messages** removes one chat's messages from the app; it cannot be undone. Done chats are deleted
   by themselves 90 days after you marked them done. To do chats never are. Customers, orders and Facebook itself do not change.
5. **Where it is kept.** The key and the messages are in `data/facebook/`, outside the book and its copies. Never share that folder. On a new
   computer, connect again and choose the chats to bring in.
6. **Your phone**, once unlocked with the PIN, can read the chats and send replies. Connecting, disconnecting and
   deleting work only on the computer running the app.
7. Use one copy of the app with Facebook. Two connected copies each keep their own chats and Done marks.
8. **Private server only:** `app.py --manage-from-any-device` lets any device that can open the app connect, disconnect and delete.
   The app has no login, so the network's own access rules are the only lock. It turns the lock off, so never use it at home. `start.py` does not set it.
9. Upgrading to 2.16.0 adds two tables to the book (version 12). A copy is kept as `before-upgrade-...`; older versions of the app
   cannot open an upgraded book.
10. **Replying.** Write in the box below the messages and press **Send**. It works on the computer running the app and on a phone unlocked with the PIN, until 24 hours
   after the customer's last message. On a private server the box offers **Copy reply** and **Open Messenger**. If Facebook refuses, the text
   stays and the page says why. Change the text to try again. If the connection drops, the app checks the chat and never
   sends again by itself. Once Meta says that replying is not allowed, the app only copies, until a new key is connected.
11. **Which order?** Messages are grouped by order. Press **Move** to correct a match. The rules are in `bakery/matching.py`.
12. **Questions in Messenger** (More > Facebook Page) shows the texts for Meta's own questions. The guide stops at step 1 until the owner says
   the questions may go live: then set `MAY_GO_LIVE = True` in `bakery/questions.py`.
13. Upgrading to 2.17.0 lets one chat have several orders (book version 13). A copy is kept as `before-upgrade-...`; older versions of the app
   cannot open the upgraded book.

## Packing and delivery

1. Open the bake, then **Packing and delivery**. Each confirmed order has its loaves, address, amount to pay, a tracking box and
   two ticks: **Packed**, then **Picked up / Delivered / Given to rider / Sent**. Ticks save by themselves. The sheet can be printed.
2. **Loaf labels**: one for each loaf, with customer, loaf type, delivery method and date. **Address labels**: one for each box that is
   not picked up, **With** or **Without shop address**. Both print on A4 and are cut along the dashed lines. Orders already handed
   over are left out; the links on one order print that order only.
3. **Orders > Shop address** holds the sender name, phone and address.
4. Changing the loaves, date, method or address of a packed order removes its Packed tick and says so on the sheet.
5. The bake is **Completed** when every order is handed over. If nothing is ticked there, it goes by date as before.

## Upgrading to 2.6.0

Old bake logs, one per style, move to the container that held that style. Ticks made on the old Bake day list are not carried over.

## Upgrading from 2.0.0-sliceA.1

Stop the app and start it again. The first start saves `data/backups/before-upgrade-....db`, then adds the recipe and
preparation tables. Cycles, plans and bake logs are kept. Version 2.0.0-sliceA.1 must not be used on the upgraded book.

## Main menu

Phone: a bar at the bottom with **Bakes**, **Orders** (Customers is a tab inside), **History** and **More** (Recipes, Step times,
Prices and fees, Backup). From 900 px wide: the same as a list at the left. Old addresses still work. To swap History and Recipes,
move their lines between `MENU` and `MORE` in `bakery/screens.py`. Layout tests need a browser:
`uv run --with playwright python3 -m unittest tests.test_layout`; without one they are skipped.

## Backup

One dated file per day used, in `data/backups/`, written after midnight or when the app stops, whichever comes
first. If the machine loses power, the copy is written at the next start. The last 14 are kept. "Before-restore"
and "before-upgrade" copies are extra and are never deleted automatically.

## Restore: do this once in the rehearsal

On screen: **More → Backup → Restore…**, read both columns of counts, tick the box, **Replace book**. The next screen shows
the counts again; they must equal the "This copy" column.

By hand, if the app will not start:

1. Stop the app.
2. Move `data/bakery.db` somewhere safe.
3. Copy the chosen `data/backups/bakery-YYYY-MM-DD.db` to `data/bakery.db`.
4. Run `python app.py --counts --book data/backups/bakery-YYYY-MM-DD.db`, then `python app.py --counts`.
   The two lists must match. A copy made before 2.7.0 shows "not in this book" for orders and customers. Orders kept in rc.5
   are not in this app.
5. Start the app.

## Rules the developer had to choose

- The owner's rule of 2027-01-01 (ideal 24 + 2, maximum 32, warn) replaces requirements section 4 rule 1 (24 hard, oven 28).
- The Thursday 18:00 lock comes from requirements section 4 rule 2. The 20:00 order close is not enforced.
- A cycle becomes past, and append-only, when the Sunday after the bake ends. Filling a blank later is allowed
  and leaves a timestamped note.
- "Complete" means every field except levain times, bulk end, issues and feedback.
- A container's scores and baked weight are the average of its checked loaves.
- Starting values for 260/260 °C and 45 minutes per load come from requirements R8; 1 hour and 7 loaves from the owner.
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
