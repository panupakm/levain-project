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
- **AC10.5** The app sends a message to a customer only when a person presses Send (R11). It offers an English or Thai summary to copy. Thai ends in "ค่ะ", and waiting customers are told nothing about paying.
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

### R11: Better ordering through Messenger (added 2027-01-02)

The owner replies to customers from Levain, sees which messages belong to which order, and corrects a wrong match. Customers will choose from Meta's own built-in questions; Levain writes the answers to copy. The screens were approved for building and testing with made-up data. Not approved yet: turning the questions on in Meta (AC11.1, AC11.2; the guide stops at its first step until then), connecting the real Page, and sending from a phone or on Railway. Whether Meta accepts replies is unknown until the reply test.

**Matching messages to an order**

Rules only: no AI, and no message text leaves Levain.

An order is **open** in a chat when it was saved from or linked to that chat, is not cancelled, and its delivery date is no more than 3 days ago.

1. Saving an order from a chat links it to the messages not yet linked to an order, except those marked "Not about an order". If the form was opened with New order for chosen messages, it links only those.
2. A later message is matched in this order:
   - it replies to a message already linked to an open order: that order;
   - it contains exactly one open order's number with the # sign, such as "#12": that order, even if it also looks like a new order. Numbers without #, or of orders not open in this chat, are ignored;
   - the chat has exactly one open order, and the message does not look like a new order: that order;
   - otherwise: **Which order?** Levain does not guess.
3. A message sent by the shop goes with the message just before it, and moves with it. It never causes "Which order?". Automatic FAQ answers are not matched. Several unclear messages in a row get one question, not one each.
4. A message **looks like an order** when it is the "Order sourdough" question, or has a loaf name and a number (English or Thai). Levain only shows a label; it creates nothing.
5. **Correcting:** each group shows its order. "Move" offers the chat's orders, "New order" and "Not about an order". Tick boxes choose which of the group's messages move; all start ticked. His choice always wins and is never changed by a later check.

**Three rules the owner confirmed on 2027-01-02** (each is decided in one place in `bakery/matching.py`):

1. **3 days:** an order stops collecting messages 3 days after its delivery date. The prototype shows only an order delivered 10 days ago.
2. **Every other message:** with one open order, all messages go to it, even "Hello" or a question about something else, unless they look like a new order. The prototype shows only "Can you deliver after 5?".
3. **Cancelled order:** its messages stay in the chat but lose their order heading. They are not moved to another order and do not ask "Which order?".

**Made-up examples**

| Chat state | Message | Result |
| --- | --- | --- |
| No order | "Order sourdough" | Looks like an order |
| No order | "2 country please" | Looks like an order |
| Open order #12 | "Can you deliver after 5?" | #12 |
| Open order #12 | "I'd like 1 more cheese" | Which order? (add to #12, or new) |
| Open orders #12 and #15 | "Is it ready?" | Which order? |
| Open orders #12 and #15 | "#15 please leave at the gate" | #15 |
| Only order delivered 10 days ago | "Hello" | No order |

**In Messenger**
- **AC11.1** A person starting a new chat with the Page sees three choices: order sourdough, next batch, loaf types. Each tap gets its answer with Levain switched off.
- **AC11.2** Each choice and answer is short, in Thai and English. Thai answers end in "ค่ะ".
- **AC11.3** Levain shows the three answers ready to copy. Next batch and loaf types use the book's current data. When the answer differs from the one he last marked as updated in Meta, Levain says so.
- **AC11.4** A step-by-step guide in Levain shows how to set the questions up in Meta, and can be stopped and resumed. Levain does not change the Page itself.

**Talking from Levain**
- **AC11.5** He can write and send a text reply from a chat. Nothing is sent without a person pressing Send, including order summaries and quick answers.
- **AC11.6** Three quick answers (how to order, next batch, loaf types) and the order summary can be put in the reply box and edited before sending.
- **AC11.7** While a chat is open on screen, Levain checks that chat about every 30 seconds. It stops when the page is hidden or unused for 10 minutes, and obeys Facebook's slow-down. Otherwise it stays at 5 minutes.
- **AC11.8** The chat shows how long he can still reply. After 24 hours from the customer's last message, Send is off and the screen offers Open Messenger.
- **AC11.9** Pressing Send twice sends once. If the connection drops and the result is unknown, Levain says so, does not retry by itself, and checks the chat.
- **AC11.10** A refused reply stays in the box, with the reason in plain words. Nothing is shown as sent until Facebook accepts it.
- **AC11.11** Sending is a protected action, with AC10.15's Origin and Host checks. It works only on the computer running the app; the server refuses it from any other device, including over Wi-Fi. `--manage-from-any-device` never allows sending. Other devices get Copy reply and Open Messenger. This is the rule for this version. The PIN version then allows sending from an unlocked phone at the private address (`REQUIREMENTS-PIN-DRAFT.md`, P3). "The computer running the app" is still checked by IP address and Host, which a bot may pass, so his Page stays unconnected until the lock in that file is approved, built and tested. Once the lock is approved, "the computer running the app" here means a browser signed in through it (L2, L4); an IP address or Host is not enough.
- **AC11.12** Text typed or sent is stored with the chat, outside the book and its backups, and is deleted with the chat (AC10.7, AC10.9 to AC10.13).

**Matching**
- **AC11.13** The rules and every example above give the result shown.
- **AC11.14** One chat can have several orders. Each order shows its messages, and each message shows its order.
- **AC11.15** When a message could belong to more than one open order, or looks like a new order while one is open, Levain asks "Which order?" and attaches nothing until he answers. With exactly one open order, other messages go to it.
- **AC11.16** He can change a match, and later checks keep his change.
- **AC11.17** Matching never creates, changes or cancels an order, and fills in nothing.
- **AC11.18** Cancelling an order or changing the chat's customer leaves no message matched to that order, and none is moved to another order. The same holds after an older book is restored.
- **AC11.20** Every order, old or new, shows its number on its page, in order lists and on "Order saved". The summary has the line "Order #12" / "ออเดอร์ #12" just above the loaves. An order keeps its number when it is changed or cancelled.

**Both**
- **AC11.19** Someone who has not seen it before can, without help, choose a question in Messenger, and in Levain reply and correct a match.

### R12: The lock on the owner's computer and the phone PIN (added 2027-01-02)

Approved for the copy on the owner's computer. A private server (`--manage-from-any-device`) is unchanged by it.

- **AC12.1** Every page, photo, data address and POST needs a browser signed in with a one-time link, also from loopback. Without it every address gives the same page, with nothing about the bakery.
- **AC12.2** The link is made at start and opened in the usual browser, or shown in the Terminal window after Return. It works once, for 10 minutes, and a newer one cancels it. It is never written to a file, a pipe or a page.
- **AC12.3** Only hashes of sign-ins are kept, in an owner-only file beside the book and outside its copies. Each copy of the app has its own cookie name.
- **AC12.4** One host name, `[::1]`; `localhost` and `127.0.0.1` are redirected to it, and refused for saving. Without IPv6 the app falls back to `127.0.0.1`, and its window warns not to connect Facebook.
- **AC12.5** The app never listens on the Wi-Fi. Phones use one configured HTTPS address, which arrives on a port of its own, and are never "this computer".
- **AC12.6** A phone shows nothing until the PIN is entered, and stays unlocked for up to 12 hours. Lock, a restart or a new PIN locks it sooner. What was typed stays on the page; nothing is saved or sent by itself.
- **AC12.7** An unlocked phone can use the app and send replies. Connecting, disconnecting, deleting messages and setting the PIN stay on the computer.
- **AC12.8** Six digits, not one repeated digit or a run; only a salted slow hash is kept. 5 wrong tries stop unlocking for 15 minutes, then an hour after each 5 more, also across a restart. A new PIN on the computer ends the wait.
- **Replaced on the owner's computer:** AC10.8 (reading on phones without a PIN, and its switch) and AC11.11 (sending only from the computer).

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

Changed 2027-01-01 by the owner: Facebook orders are now wanted, as R10 describes. Customer self-ordering, notifications, and reading addresses from message text are still not wanted.
