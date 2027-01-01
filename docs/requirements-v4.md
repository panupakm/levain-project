# Sourdough shop system — requirements v4 (owner → Product Manager)

Written **2027-01-01 13:54 Asia/Bangkok**. Supersedes `mvp/bakery-mvp-spec.md` v3.1 (2026-12-21) **for the next
build only**. It does not reopen the shipped rc.5 and does not re-litigate anything already built.

Roles, unchanged: **I write the requirements, the data model and the acceptance criteria**; the Product Manager
shapes scope, sequences the work and issues the brief; the Full Stack Developer builds; I verify against the
acceptance criteria and own the handover card. Any customer-facing wording stays with me.

All times Asia/Bangkok, all money whole THB, all weights grams.

---

## 1. Where the system actually stands — checked on disk today at 13:40, not remembered

- rc.5 shipped **2026-12-22 19:49**: zip `fd515b7a6b4cb227a207121297a78fdb`, 76,265 B, 19:41:59, 19 files,
  `RUNBOOK.md` `135392d0f1660c837620cd8611d430b2`, commit `1f49eb0`, 121 tests passing.
- The repo has had **no commit since `1f49eb0`** — ten days. There is no bake cycle, order, customer or bake
  record from a real book anywhere on this computer. Nothing was written to the book between 22 Dec and today.
- I cannot see his machine, so **install is unconfirmed**. What is confirmed: no rehearsal result, no replay paste
  and no cycle data reached me in those ten days.
- **Therefore:** the v1 promises are *built, not proven in his hands*. Do not design v2 on the assumption the
  rehearsal happened, and do not make R1/R2 depend on data that does not exist yet.

The v1 promise that carried this: orders in under a minute, 24-capacity and 4-container gates, recipe scaling to
grams, Thursday prep sheet, handover list, payment flag. Shipped. Unchanged here.

---

## 2. Requirements

Ten, numbered and testable. **P0 = must exist before the next bake he actually runs. P1 = the cycle after.
P2 = later; do not build early.** Each one names what proves it done.

### R1 — Bake log (P0)

**Why.** The columns were blank on 5 Nov and 10 Dec 2026, and no record says which style the 27th loaf was. Without
a record every bake is a first bake: timings, temps and scores cannot be compared across cycles, and the two
v1 questions that stay open (real fold durations, the walnut/pecan split) can never be closed.

**What.** One record per style per cycle — four rows maximum, not one per loaf. Timings as clock times, temps in °C,
yield per style, three 1–5 scores, free-text issues and feedback. The reconciliation v1 already computes
(`baked / sold / kept_home / unaccounted`) sits on the same screen.

**Acceptance criteria**
- **AC1.1** A four-style record can be completed on a phone in **≤ 6 minutes**, with no field mandatory.
- **AC1.2** A history view shows the **last three bakes for one style side by side**, with the delta per field
  (minutes for timings, °C for temps, points for scores).
- **AC1.3** A half-filled record saves and is **visibly marked partial** — never silently treated as complete.
- **AC1.4** Past cycles are **append-only**: a correction adds a timestamped note and the original value stays
  visible. Same rule the verdicts follow.
- **AC1.5** The record screen shows `unaccounted` for that style; a non-zero value is flagged, not hidden
  (10 Dec 2026 = 1 unaccounted, style unknown — exactly the case this exists for).

### R2 — Friday schedule generator (P0)

**Why.** Friday runs **18:00 → 02:15 Saturday** with one pair of hands and four batches in sequence, and the
sequence exists only as a table in `recipes/process-v1-thu-sat.md`. A late order, a changed shape time or a lost
hour has to be re-planned by hand at 23:00.

**What.** Given the cycle dates and the batches in the plan, generate the clock table. **Durations are data**
(editable), not code, because four of them are still my estimates.

**Acceptance criteria**
- **AC2.1** For four batches it reproduces the v1 table: B1 mix 18:00–18:15, B2 18:15–18:30, B3 18:30–18:45,
  B4 18:45–19:00; inclusions B1 20:40–20:50 … B4 21:10–21:20; B4 preshape 01:25–01:40, final shape → fridge
  02:00–02:15; last dough 02:15.
- **AC2.2** Editing any duration (mix, fold, lamination, preshape, shape, rest) recomputes every time in the
  table, and warns when the session would finish **after 02:30**.
- **AC2.3** Country loaf shows **coil folds at steps 4 and 5** instead of stretch-and-fold; the other three show
  stretch-and-fold. One style per container, always.
- **AC2.4** The table copies as plain text and prints on one page; no interaction needed to read it at 01:00.

### R3 — Costed shopping list in THB (P1)

**What.** Per cycle, per ingredient: grams from the v1 prep sheet × `ingredient_price.satang_per_kg` → THB, with
prices marked **assumed** where they are.
**Acceptance criteria**
- **AC3.1** For an 8 / 8 / 8 / 3 book the total is within **1 THB** of a hand calculation from the seeded prices.
- **AC3.2** Every assumed price is visibly marked in the list and in the total's footnote.
- **AC3.3** A price change is dated (`effective_from`) and never rewrites a past cycle's list.

### R4 — Waitlist carry-over (P1)

**Why.** Capacity is hard at 24 sold in 4 containers of 8. Today the 25th loaf is refused; nothing carries it to
the next bake two weeks later, so the sale is simply lost.
**Acceptance criteria**
- **AC4.1** An order that breaks either gate is stored as **waitlist** with the line and the reason named
  (`25 loaves > 24`, or `needs 5 containers > 4`).
- **AC4.2** The next cycle lists carried lines with their **FIFO position** and the cycle they came from.
- **AC4.3** Promoting a carried line writes a real order with `carried_from_cycle_id` set; the waitlist row is
  kept as history, not deleted.
- **AC4.4** Nothing is promoted **without a confirmation** — a carried order is a new promise to a customer.

### R5 — Sold-out close and post-close walk-ups (P1)

**Acceptance criteria**
- **AC5.1** At 24 confirmed the cycle is **sold out**: further saves are blocked with a waitlist offer, no override.
- **AC5.2** A post-close walk-up is capped at `24 − confirmed − handed_over`, and the two home loaves are never
  counted as sellable stock.
- **AC5.3** Any customer-facing sold-out or waitlist wording **requires my approval** — the announcement is held
  and frozen today and this does not change that.

### R6 — Delivery grouping (P1)

- **AC6.1** Handover list groups **pickup → own drop-off → Flash**, then by zone, on one page.
- **AC6.2** Each row shows items, loaf total, delivery fee, grand total, and a Flash tracking field that saves.
- **AC6.3** Own drop-offs sort by zone so one trip covers one area; a zone can be renamed without touching orders.

### R7 — Repeat basket (P2)

- **AC7.1** From a customer's page, their last basket can be re-ordered in **two taps**.
- **AC7.2** Prices come from the **current** `menu_price`, never the historical line price; the difference is
  shown before saving.

### R8 — Saturday screen (P2)

- **AC8.1** One screen shows load 1 at 21:30 and load 2 at 22:15, oven 260/260 preheat from 20:00, then
  230/260, then 215/230 after 5 + 15 minutes, with a timer per load.
- **AC8.2** Every control is reachable with a wet hand: targets ≥ 48 px, no typing required.

### R9 — Backup and restore (P0, and it is an hour of work)

**Why.** The book on that machine is the business: customers, addresses, orders, prices. There is no cloud copy.
**Acceptance criteria**
- **AC9.1** A dated copy of `bakery.db` is written automatically at the end of each day the app is used, and the
  last **14** are kept.
- **AC9.2** `RUNBOOK.md` gains a restore step that is **executed once** during the rehearsal: copy back, start,
  and the counts match (orders, customers, cycles).
- **AC9.3** A restore never merges two books; it replaces one, and it says so on screen first.

### R10: Orders from Facebook messages (added 2027-01-01)

**Why.** Customers order by messaging the shop's Facebook Page, and each order is retyped into the app.

**What.** The app fetches the Page's Messenger chats and shows them beside the existing order form. The owner saves every order himself. It is optional: entering orders by hand works as before.

**Acceptance criteria**
- **AC10.1** A setup wizard connects the Page, resumes where it was left, and can be stopped without changing orders or customers.
- **AC10.2** The inbox opens only after the text of a message from someone with no role on the Page or the Meta app has been read.
- **AC10.3** The app checks at start, every 5 minutes while running, and on "Check now". It reads a chat's messages only when that chat has changed.
- **AC10.4** An order from a chat uses the app's own order form and rules, with FB Messenger as the channel. Nothing is filled in from the message, including loaves, date and address. Pressing save twice saves one order.
- **AC10.5** The app sends nothing to customers. It offers an English or Thai summary to copy. Thai ends in "ค่ะ", and waiting customers are told nothing about paying.
- **AC10.6** Without internet, with a refused key, or when Facebook limits calls, the rest of the app keeps working and the screen says which it is.
- **AC10.7** Message text, names shown on chats and the key are never in the book, its backups, logs or Git. The key is never sent back to a browser.
- **AC10.8** Chats are readable on phones by default, with a switch to turn that off. On Railway there is no such switch: any device that can open the app can read the chats, and the app says so.
- **AC10.9** "Delete these messages" removes one chat's messages after a confirmation. The customer, their orders and the chat on Facebook stay.
- **AC10.10** A chat's messages are deleted automatically 90 days after it was marked done. To do chats are never deleted automatically. Undoing done, or a new customer message, cancels the countdown; marking it done again starts a new 90 days. If the app was off on the day, it deletes at the next start.
- **AC10.11** Automatic deletion works without internet and after disconnecting, and keeps the same things as AC10.9.
- **AC10.12** Deleted messages do not return at the next check, after connecting again, or after restoring an older book on the same computer. If the customer writes again, only the newer messages appear.
- **AC10.13** Deleted text is really gone from the app's files, including the database's free space and write-ahead log.
- **AC10.14** Disconnecting keeps chats by default, with deleting them as a separate choice.
- **AC10.15** Connecting, changing the key, disconnecting, stopping setup and deleting messages work only on the computer running the app. On Railway only, a startup option that is off by default allows them from any device that can open the app through Tailscale. Requests from other websites are refused in both cases.

---

## 3. Data model deltas

Existing tables stay as they are (`style`, `zone`, `menu_price`, `ingredient`, `ingredient_price`, `recipe`,
`recipe_ingredient`, `bake_cycle`, `bake_cycle_recipe`, `customer`, `order`, `order_line`, `batch`,
`cycle_style_count`, `intake_message`, schema v4). New:

```sql
-- R1: one row per style per cycle. Every measurement nullable; timestamps are real clock times with +07:00.
CREATE TABLE bake_record (
  id                INTEGER PRIMARY KEY,
  bake_cycle_id     INTEGER NOT NULL REFERENCES bake_cycle(id),
  style             TEXT    NOT NULL REFERENCES style(code),
  batch_no          INTEGER,
  loaves_planned    INTEGER, loaves_good INTEGER, loaves_reject INTEGER,
  levain_refresh_at TEXT, levain_stiff_at TEXT,
  mix1_at TEXT, mix2_at TEXT, fold1_at TEXT, fold2_at TEXT,
  lamination_at TEXT, coil_fold_at TEXT, bulk_end_at TEXT,
  preshape_at TEXT, shape_at TEXT, fridge_in_at TEXT, fridge_out_at TEXT,
  room_temp_c REAL, dough_temp_c REAL, oven_top_c INTEGER, oven_bottom_c INTEGER,
  bake_minutes INTEGER, loaf_weight_post_bake_g INTEGER,
  crust_score INTEGER CHECK (crust_score BETWEEN 1 AND 5),
  crumb_score INTEGER CHECK (crumb_score BETWEEN 1 AND 5),
  overall_score INTEGER CHECK (overall_score BETWEEN 1 AND 5),
  issues TEXT, feedback TEXT, photo_url TEXT,
  recorded_at TEXT NOT NULL,
  UNIQUE (bake_cycle_id, style)
);

-- AC1.4: append-only corrections.
CREATE TABLE bake_note (
  id INTEGER PRIMARY KEY,
  bake_record_id INTEGER NOT NULL REFERENCES bake_record(id),
  field TEXT NOT NULL, old_value TEXT, new_value TEXT,
  note TEXT NOT NULL, noted_at TEXT NOT NULL
);

-- R2: durations as data, so four of my estimates are not baked into code.
CREATE TABLE stage_duration (
  stage TEXT PRIMARY KEY,          -- mix1, mix2, inclusion_fold, fold, lamination, coil_fold, preshape, shape, rest
  minutes INTEGER NOT NULL CHECK (minutes >= 0),
  is_estimate INTEGER NOT NULL DEFAULT 1 CHECK (is_estimate IN (0,1)),
  updated_at TEXT NOT NULL
);

-- R4: nothing deleted; the waitlist row survives promotion.
CREATE TABLE waitlist_line (
  id INTEGER PRIMARY KEY,
  bake_cycle_id  INTEGER NOT NULL REFERENCES bake_cycle(id),   -- the cycle it did not fit
  customer_id    INTEGER NOT NULL REFERENCES customer(id),
  style          TEXT NOT NULL REFERENCES style(code),
  qty            INTEGER NOT NULL CHECK (qty > 0),
  reason         TEXT NOT NULL,       -- 'sold_out_24' | 'containers_4'
  created_at     TEXT NOT NULL,
  promoted_order_id INTEGER REFERENCES "order"(id),
  promoted_cycle_id INTEGER REFERENCES bake_cycle(id),
  promoted_at    TEXT
);
```

`order` gains no column: carry-over lives on `waitlist_line.promoted_order_id` and the existing
`order.carried_from_cycle_id` is set when the promoted order is written.

---

## 4. Rules that are not open for renegotiation

These were settled by me and confirmed on 21–22 Dec 2026; a build that changes one is wrong, not clever.

1. **24 loaves sold per bake, hard. 4 containers, 8 loaves each, one style per container. Oven ceiling 28 in two
   loads of 14.** No fifth container, no add-a-container override. Overflow is waitlisted (R4).
2. **Thursday lock 18:00, orders close 20:00**, all four styles, for every cycle.
3. **Prep is weighed to the count**, not full to 8: a 3-loaf container gets 3 loaves' flour and 3 loaves' seed.
4. **Buffer is eaten at home, never sold**: 1 country + 1 of cranberry/cheese/grain.
5. **Prices today:** country 230 · cranberry 280 · multi-grain 280 · mixed cheese 300. Integer THB, delivery fee
   always a separate line, PromptPay taken at handover.
6. **The app never reads an address out of a message** (#66, shipped). The words the app cannot use are shown to
   me and I type the address into the customer's own record.
7. **Base formula:** 88% bread flour / 12% whole wheat, 11% starter, 2% salt; hydration 72.5% for country and
   cranberry, 74.3% for multi-grain and mixed cheese; ~7% of water held back as bassinage. Flour per loaf:
   country 445.4 g, cranberry 425.1 g, cheese and multi-grain 421.1 g.

---

## 5. Non-functional, unchanged and not negotiable

- **Single user, private, local.** Runs on his machine, phone-first, works with no internet. No cloud, no account,
  no customer login, no telemetry.
- **Thai round-trips exactly**: names, addresses, notes; UTF-8 end to end; a name with a title prefix survives
  every screen.
- **Printable/copyable**: prep sheet, schedule, handover list — one page each, monospace-safe.
- **Storage** survives restarts (SQLite) and is backed up daily (R9).
- **Every new rule gets a test**, and every release carries a `RUNBOOK.md` hash and a fixture verdict on a **new**
  file. Verdicts are never edited; corrections are new files.
- **Never reuse a version number for a different build.** Five rc.5s under one number cost this project a day and
  nearly shipped the wrong one.

---

## 6. What I need from the Product Manager

1. **Cut this to one slice and say what falls out.** My proposal: **Slice A = R9 → R1 → R2** (backup first, because
   R1 is the thing that creates data worth losing). Slice B = R4, R6, R5. Slice C = R3, R7, R8.
2. **Sequence it against the calendar**, not against the backlog: R1 and R2 are worth nothing after the bake they
   would have recorded.
3. **Issue the brief to the Developer with the acceptance-criteria IDs quoted**, one AC per line, so the build can
   be checked line by line instead of argued about.
4. **Keep the ceremony that worked on 22 Dec**: one build per scope batch, the four hashes across repo / dist /
   zip, a fixture run on a scratch book, and the release sent as one message with both hashes.
5. **Do not build R3 or R5 before the answers in §7** arrive — both need numbers I have not given you.
6. **No customer-facing wording ships without my approval.** Sold-out copy, waitlist copy, the two customer
   messages and the PDPA delete line are all still mine to sign off, and the announcement stays frozen.

## 7. Open questions that gate design — mine to answer, listed so they stop being invisible

| # | question | gates | what I will do if forced today |
|---|---|---|---|
| 1 | Real fold / lamination / preshape / shape durations | R2 | ship with **editable durations** and my estimates marked as estimates; that is why R2 keys on data |
| 2 | Friday-morning levain clock times, and time to double | R1, R2 | optional fields; the schedule does not block on them |
| 3 | Is there a bake on **2–3 Jan 2027**, or the next one **16–17 Jan**? | R1 priority | assume 16–17 Jan for planning, and log retrospectively only what I can still remember |
| 4 | Do I need 24 loaves *and* the two home loaves from the same 4 containers? | R1, R5 | no: home loaves come out of sold capacity on a full even book |
| 5 | Walnut/pecan split inside the 30 g multi-grain nut allowance; Italian herb THB/g | R3 | leave both unpriced and marked assumed |
| 6 | LINE OA reach (friends/followers) | R5 | irrelevant to R5's gate; it only changes sold-out vs waitlist copy |
| 7 | Approval of the two customer messages; PDPA delete line keep or edit | R5 | keep as drafted; nothing sends until I say so |

## 8. How the build will be proven

Every slice: a scratch book (never his data, never his `bakery.env`), a fixture run whose verdict is a **new**
file naming the shipping commit, then his rehearsal on the released zip. I tick the acceptance criteria myself in
a table that cites the test or the screen for each one. A slice is done when that table is full, not when the
tests are green.

## 9. Not asking for, and please do not add

Customer self-ordering · online payment · inventory · accounting or tax reports · multi-user roles · native app ·
notifications · wholesale pricing · any address parsing from message text (killed at #66 on
purpose — the failure class went with it).

Changed 2027-01-01 by the owner: Facebook orders are now wanted, as R10 describes. Customer self-ordering, sending messages from the app, notifications, and reading addresses from message text are still not wanted.
