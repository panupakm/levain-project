"use strict";
let dirty = false;
document.addEventListener("input", e => { if (e.target.closest("form[data-log]")) dirty = true; });
document.addEventListener("submit", () => { dirty = false; });
window.addEventListener("beforeunload", e => { if (dirty) e.preventDefault(); });
document.addEventListener("click", e => {
  const b = e.target.closest("button");
  if (!b) return;
  if (b.dataset.now) {
    document.getElementById(b.dataset.now).value = new Intl.DateTimeFormat("en-GB",
      {timeZone: "Asia/Bangkok", hour: "2-digit", minute: "2-digit", hourCycle: "h23"}).format(new Date());
    dirty = true;
  }
  if (b.dataset.clear) {
    document.querySelector(`input[name="${b.dataset.clear}"][value=""]`).checked = true;
    dirty = true;
  }
  if (b.dataset.fill) {
    for (const [k, v] of Object.entries(JSON.parse(b.dataset.fill))) {
      const el = document.getElementById(k);
      if (el && !el.value) { el.value = v; dirty = true; }
    }
  }
  if (b.dataset.copy) {
    b.textContent = copyText(document.getElementById(b.dataset.copy)) ? b.dataset.done || "Copied" : "Selected: copy it now";
  }
  if (b.dataset.finish === "1") finish(b);
  if (b.dataset.finish === "other") askTime();
  if (b.dataset.print) window.print();
});

// execCommand also works over plain http on the phone, where navigator.clipboard is absent.
function copyText(from) {
  let t = from;
  if (!("value" in from)) {
    t = document.createElement("textarea");
    t.value = from.textContent; t.readOnly = true; t.className = "sr";
    from.after(t);
  }
  t.focus({preventScroll: t !== from}); t.select();
  const ok = document.execCommand("copy");
  if (t !== from) t.remove();
  return ok;
}

// Preparation sheet: each change saves itself; the server sends back the row as it now stands.
// What is already saved is locked; Edit opens that row. Blank boxes stay open. Saved means: as the app sent it, not as typed since.
function lockRows() {
  for (const tr of document.querySelectorAll("#sheet tr:not([data-seen]), .sheet tr:not([data-seen])")) {
    tr.dataset.seen = "1";
    const kept = [...tr.querySelectorAll("[data-save]")].filter(x => !x.disabled && (x.type === "checkbox" ? x.defaultChecked : x.defaultValue.trim()));
    if (!kept.length) continue;
    for (const x of kept) x.disabled = true;
    const b = document.createElement("button");
    b.type = "button"; b.className = "quiet edit noprint"; b.textContent = "Edit";
    b.setAttribute("aria-label", `Edit: ${(kept[0].getAttribute("aria-label") || tr.cells[0].querySelector("a")?.textContent || tr.cells[0].textContent).replace(/: done$/, "")}`);
    b.onclick = () => { for (const x of kept) x.disabled = false; b.remove(); kept[0].focus(); };
    tr.cells[0].append(b);
  }
}
// Why the app did not save. 401: this browser is no longer signed in, or this phone is locked and lock.js says so.
function whyNot(res, page) {
  const said = page.querySelector(".flag[role=alert]")?.textContent;
  return res.status !== 401 ? said || "Reload the page and try again." : document.getElementById("gate") ? "" : `This browser is not signed in. ${NEWTAB} to sign in.`;
}
const NEWTAB = "Open Levain in a new tab";
function tell(el, text) {  // as textContent, with those words as a link
  const [before, ...after] = text.split(NEWTAB), a = document.createElement("a");
  a.href = "/"; a.target = "_blank"; a.rel = "noopener"; a.textContent = NEWTAB;
  el.replaceChildren(before, ...(after.length ? [a, after.join(NEWTAB)] : []));
}
let queue = Promise.resolve();
function saveRow(tr, what) {
  const box = tr.querySelector("[data-save=done]"), weight = tr.querySelector("[data-save=actual]");
  const form = new URLSearchParams({what, done: !box || box.checked ? "1" : "0"});
  if (tr.dataset.order) {
    const el = tr.querySelector(`[data-save=${what}]`);
    form.set("order", tr.dataset.order); form.set("value", el.type === "checkbox" ? (el.checked ? "1" : "0") : el.value);
  } else if (tr.dataset.field) { form.set("field", tr.dataset.field); form.set("key", tr.dataset.key); }
  else if (tr.dataset.task) form.set("task", tr.dataset.task);
  else { form.set("batch", tr.dataset.batch); form.set("item", tr.dataset.item); }
  if (weight && !tr.dataset.order) form.set("actual", weight.value);
  const sent = weight && weight.value;
  dirty = true;
  queue = queue.then(async () => {
    let problem = "Not saved. Is the app still running?";
    try {
      const res = await fetch(document.getElementById("sheet").dataset.url, {method: "POST", body: form});
      const page = new DOMParser().parseFromString(await res.text(), "text/html");
      const row = page.getElementById(tr.id);
      if (res.ok && row) {
        for (const id of ["days", "seg", "txt", "next"]) document.getElementById(id)?.replaceWith(page.getElementById(id));
        // One finished step moves the others, so refresh them too, except a row being typed in or not saved.
        for (const old of tr.dataset.step ? document.querySelectorAll("tr[data-step], tr[data-live]") : []) {
          const fresh = page.getElementById(old.id);
          if (old.id !== tr.id && fresh && !old.contains(document.activeElement) && !old.querySelector("[data-failed]")) old.replaceWith(fresh);
        }
        const now = document.getElementById(tr.id);
        if (!weight || now.querySelector("[data-save=actual]").value === sent) {  // not retyped meanwhile
          const focus = now.contains(document.activeElement) && document.activeElement.dataset.save;
          now.replaceWith(row);
          lockRows();
          if (focus) (row.querySelector(`[data-save=${focus}]:enabled`) || row.querySelector(".edit"))?.focus();
        }
        lockRows();
        dirty = !!document.querySelector("[data-failed]");
        return;
      }
      problem = "Not saved. " + whyNot(res, page);
    } catch { /* the app could not be reached */ }
    const now = document.getElementById(tr.id);
    now.querySelector("[data-failed]")?.remove();
    const msg = document.createElement("small"), again = document.createElement("button");
    msg.className = "tag"; msg.dataset.failed = "1"; msg.setAttribute("role", "alert"); tell(msg, problem + " ");
    again.className = "quiet"; again.type = "button"; again.textContent = "Try again";
    again.onclick = () => saveRow(now, what);
    msg.append(again);
    now.cells[0].append(msg);
  });
}
document.addEventListener("change", e => {
  const what = e.target.dataset.save;
  if (what) saveRow(e.target.closest("tr"), what);
});
// Now tab: one job. The next job appears only after the app confirms that this one is saved.
const hhmm = t => {  // minutes from midnight of the dough day; below 0 is a day before it
  const m = (t % 1440 + 1440) % 1440;
  return `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
};
const mins = n => n < 60 ? `${n} min` : `${Math.floor(n / 60)} h${n % 60 ? ` ${n % 60} min` : ""}`;
const nowMin = () => Math.floor((Date.now() - document.querySelector("[data-base]").dataset.base) / 60000);
let busy = false, calm = 0, pressed = null;

function clockTick() {  // times on the card and the "now" line, while the page stays open
  const job = document.getElementById("job");
  if (!job) return;
  const now = nowMin(), lanes = document.querySelector(".lanes"), {lo, hi} = lanes.dataset;
  lanes.style.setProperty("--now", now >= lo && now <= hi ? `${(now - lo) * 100 / (hi - lo)}%` : "-99px");
  if (!job.dataset.key) return;
  const wait = job.dataset.start - now, late = now - job.dataset.end, strong = document.createElement("strong");
  if (wait <= 720) {
    strong.textContent = job.dataset.mark + hhmm(wait > 0 ? job.dataset.start : job.dataset.end);
    job.querySelector(".by").replaceChildren(wait > 0 ? "Starts at " : "Finish by ", strong, wait > 0 ? `, in ${mins(wait)}` : "");
  }
  const p = job.querySelector(".late"), fin = document.querySelector(".finish"), list = fin.dataset.ifnow.split(" ");
  p.hidden = document.getElementById("ifnow").hidden = late <= 0;
  document.getElementById("off").hidden = late > 0;
  // While the job is late: the night as if it finished now. Past the list, each minute adds a minute.
  const i = Math.max(0, now - fin.dataset.from), j = Math.min(i, list.length - 1);
  const end = late > 0 ? Number(list[j]) + i - j : Number(fin.dataset.plan);
  fin.querySelector("strong").textContent = hhmm(end);
  document.getElementById("too-late").hidden = end <= 1590;  // 02:30
  p.textContent = `${mins(Math.max(late, 0))} late`;
}

// Returns {set} once saved, or {problem}. Throws nothing.
function send(fields) {
  const one = queue.then(async () => {
    const stop = new AbortController(), timer = setTimeout(() => stop.abort(), 12000);
    try {
      const res = await fetch(document.getElementById("sheet").dataset.url,
        {method: "POST", body: new URLSearchParams({now: "1", ...fields}), signal: stop.signal});
      const page = new DOMParser().parseFromString(await res.text(), "text/html");
      if (!res.ok || !page.getElementById("now"))
        return {refused: res.status !== 401 && !!page.querySelector(".flag[role=alert]"), problem: "Not saved. " + whyNot(res, page)};
      showNow(page);
      return {set: new URL(res.url).searchParams.get("set")};
    } catch { return {problem: "Not saved. Is the app still running?"}; }
    finally { clearTimeout(timer); }
  });
  queue = one.then(() => {});
  return one;
}

function showNow(page) {
  for (const id of ["days", "seg", "txt", "now", "night"]) document.getElementById(id)?.replaceWith(page.getElementById(id));
  for (const old of document.querySelectorAll("tr[data-live]")) {
    const fresh = page.getElementById(old.id);
    if (fresh && !old.querySelector("[data-failed]")) old.replaceWith(fresh);
  }
  lockRows();
  pressed = null;
  calm = Date.now() + 700;  // a double tap must not finish the next job too
  dirty = !!document.querySelector("[data-failed]");
  clockTick();
  showLast();
}

async function finish(b) {
  if (busy || Date.now() < calm) return;
  const job = document.getElementById("job"), {key, short: name} = job.dataset, oops = job.querySelector(".oops");
  busy = dirty = true;
  pressed ??= {key, at: nowMin()};
  b.textContent = "Saving…";
  oops.hidden = true;
  const {set, problem} = await send({task: key, what: "done"});
  busy = false;
  if (!problem) return saved(key, name, set);
  b.textContent = "Done";
  tell(oops, `${problem} You pressed Done at ${hhmm(pressed.at)}. Press it again, or use “Finished at another time”.`);
  oops.hidden = false;
}

// The latest finished step, kept for this tab so that Undo is still there after looking at Weigh and coming back.
const SLOT = "undo " + location.pathname;
let memo = null;
function keep(v) {
  memo = v;
  try { v ? sessionStorage.setItem(SLOT, JSON.stringify(v)) : sessionStorage.removeItem(SLOT); } catch { /* storage is off */ }
}
function kept() {
  try { return JSON.parse(sessionStorage.getItem(SLOT)) || memo; } catch { return memo; }
}
function showLast() {  // only while that step is unchanged and still the last one of its container
  const last = kept();
  if (!last) return;
  if (JSON.parse(document.getElementById("below").dataset.undo)[last.key] === last.set) undoRow(last);
  else keep(null);
}
function undoRow(last) {
  return toast(`${last.name}, saved ${last.set.slice(11, 16)}`, "Undo", () => undo(last));
}

function saved(key, name, set) {
  document.querySelector("#job .go")?.focus({preventScroll: true});
  keep(set ? {key, name, set} : null);
  say(set ? undoRow(kept()) : toast("This step was already saved."));
}

async function undo(last) {
  if (busy) return;
  busy = true;
  say(toast("Undoing…"));
  const {problem, refused} = await send({task: last.key, what: "undo", actual: last.set});
  busy = false;
  if (!problem || refused) keep(null);
  if (!problem) say(toast("Undone. The times are back as they were."));
  else say(toast(problem.replace("Not saved.", "Not undone."), refused ? "" : "Try again", () => undo(last)));
}

// A row of its own below the job card: it covers nothing, and Done does not move. It stays until the next Done or Dismiss.
function toast(text, label, act) {
  const box = document.createElement("div"), span = document.createElement("span"), x = document.createElement("button");
  box.id = "toast";
  span.textContent = text;
  box.append(span);
  if (label) {
    const b = document.createElement("button");
    b.type = "button"; b.textContent = label; b.onclick = act;
    box.append(b);
  }
  x.type = "button"; x.className = "x"; x.title = "Dismiss"; x.setAttribute("aria-label", "Dismiss");
  x.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>';
  x.onclick = () => {
    if (!busy) keep(null);
    box.remove();
    document.querySelector("#job .go")?.focus({preventScroll: true});
  };
  box.append(x);
  document.getElementById("below").replaceChildren(box);
  return text;
}
function say(text) {  // read aloud without moving focus; outside the part that is replaced
  document.getElementById("say").textContent = text;
}

function askTime() {
  if (busy || Date.now() < calm) return;
  const {key, name, short} = document.getElementById("job").dataset, now = nowMin(), dlg = document.createElement("dialog");
  dlg.setAttribute("aria-labelledby", "dt");
  dlg.innerHTML = `<form><h2 id="dt">When did it finish?</h2><p class="dim" id="dn"></p>
<input id="dv" aria-labelledby="dt dn" inputmode="numeric" autocomplete="off"><div class="quick"></div>
<p class="err" role="alert"></p><button class="main">Save</button><button type="button" class="quiet">Cancel</button></form>`;
  dlg.querySelector("#dn").textContent = name;
  const v = dlg.querySelector("#dv"), err = dlg.querySelector(".err"), save = dlg.querySelector(".main");
  v.value = hhmm(pressed?.key === key ? pressed.at : now);
  for (const back of [0, 5, 10, 15]) {
    const q = document.createElement("button");
    q.type = "button"; q.className = "quiet"; q.textContent = back ? `−${back} min` : "Now";
    q.onclick = () => { v.value = hhmm(nowMin() - back); err.textContent = ""; };
    dlg.querySelector(".quick").append(q);
  }
  v.oninput = () => { err.textContent = ""; };
  dlg.querySelector(".main + .quiet").onclick = () => dlg.close();
  dlg.addEventListener("cancel", e => { if (busy) e.preventDefault(); });
  dlg.onclose = () => dlg.remove();
  dlg.querySelector("form").onsubmit = async e => {
    e.preventDefault();
    if (busy) return;
    busy = save.disabled = true;
    const {set, problem} = await send({task: key, what: "actual", actual: v.value});
    busy = save.disabled = false;
    if (problem) { tell(err, problem); return; }
    dlg.close();
    saved(key, short, set);
  };
  document.body.append(dlg);
  dlg.showModal();
  v.select();
}

if (document.getElementById("job")) {
  const live = document.createElement("p");
  live.id = "say"; live.className = "sr"; live.setAttribute("role", "status");
  document.body.append(live);
  clockTick();
  showLast();
  setInterval(clockTick, 15000);
  document.addEventListener("visibilitychange", async () => {  // back from another app: another phone may have moved on
    if (document.hidden || busy || dirty || document.querySelector("dialog")) return;
    try {
      const res = await fetch(location.pathname), page = new DOMParser().parseFromString(await res.text(), "text/html");
      if (res.ok && page.getElementById("now") && !busy && !dirty && !document.querySelector("dialog")) showNow(page);
    } catch { /* offline: the next Done says so */ }
  });
}
if (location.pathname.endsWith("/print") && location.search === "?go=1") {
  history.replaceState(null, "", location.pathname);
  window.addEventListener("load", () => document.fonts.ready.then(() => window.print()));
}

document.addEventListener("keydown", e => {  // Enter moves to the next weight
  if (e.key !== "Enter" || e.target.dataset.save !== "actual" || e.target.tagName === "TEXTAREA") return;
  const all = [...document.querySelectorAll("[data-save=actual]:enabled")];
  const next = all[all.indexOf(e.target) + 1];
  next ? next.focus() : e.target.blur();
});

// Loaf photos: shrink each one before sending. This also drops the place where it was taken.
async function shrink(file) {
  try {
    const bmp = await createImageBitmap(file), k = Math.min(1, 2000 / Math.max(bmp.width, bmp.height));
    const c = document.createElement("canvas");
    c.width = Math.round(bmp.width * k); c.height = Math.round(bmp.height * k);
    c.getContext("2d").drawImage(bmp, 0, 0, c.width, c.height);
    const blob = await new Promise(ok => c.toBlob(ok, "image/jpeg", 0.88));
    if (blob) return new File([blob], "loaf.jpg", {type: "image/jpeg"});
  } catch { /* this browser cannot open the file; the app checks it instead */ }
  return file;
}
document.addEventListener("change", async e => {
  if (!("photo" in e.target.dataset)) return;
  const picker = e.target.closest(".picker"), real = picker.querySelector("[name=photo]");
  const save = e.target.form.querySelector("button:not([type=button])"), picked = [...e.target.files];
  e.target.value = "";  // so the same photo can be picked again after it was removed
  dirty = true;
  save.disabled = true;
  const all = new DataTransfer();
  const fresh = [];
  for (const f of picked) fresh.push(await shrink(f));
  for (const f of [...real.files, ...fresh]) all.items.add(f);
  real.files = all.files;
  save.disabled = false;
  showPicked(picker, real);
});
function showPicked(picker, real) {
  picker.querySelector(".photos").replaceChildren(...[...real.files].map((f, i) => {
    const fig = document.createElement("figure"), img = document.createElement("img"), b = document.createElement("button");
    img.src = URL.createObjectURL(f); img.alt = `Photo ${i + 1}, not saved yet`;
    img.onload = () => URL.revokeObjectURL(img.src);
    b.type = "button"; b.className = "quiet"; b.textContent = "Remove";
    b.onclick = () => {
      const left = new DataTransfer();
      [...real.files].forEach((x, n) => { if (n !== i) left.items.add(x); });
      real.files = left.files;
      showPicked(picker, real);
    };
    fig.append(img, b);
    return fig;
  }));
}

// Customer search: hides the people that do not match. Each line of data-text is a name, phone, LINE or Facebook name.
function search(box) {
  const squash = s => s.normalize("NFKC").toLowerCase().replace(/[\s().-]/g, "");
  const want = squash(box.value), words = box.value.trim().split(/\s+/).map(squash).filter(Boolean);
  const number = /^\+?\d+$/.test(want), local = want.replace(/^(\+|00)?660?/, "0");  // +66 81 is 081
  let n = 0;
  for (const li of document.querySelectorAll(".people li")) {
    const values = li.dataset.text.split("\n").map(squash), has = w => values.some(v => v.includes(w));
    li.hidden = !(has(want) || (number ? values.some(v => v.startsWith(local)) : words.every(has)));
    if (!li.hidden) n++;
  }
  document.getElementById("none").hidden = n > 0;
}
document.addEventListener("input", e => { if ("find" in e.target.dataset) search(e.target); });
// Going back to the list keeps the typed words, so the list must match them again.
addEventListener("pageshow", () => { const box = document.querySelector("[data-find]"); if (box && box.value) search(box); });
// The address is only needed when the order is not picked up; tracking only for a bike or carrier.
function delivery() {
  const how = document.querySelector("[name=delivery_type]:checked")?.value;
  for (const [id, show] of [["where", how && how !== "pickup"], ["fee", how && how !== "pickup"], ["track", !["pickup", "dropoff", undefined].includes(how)]]) {
    const el = document.getElementById(id);
    if (el) el.hidden = !show;
  }
}
// The fee follows the number of loaves until another fee is typed.
let usual = null;
function total(changed) {
  const box = document.querySelector("[data-rule]"), out = document.getElementById("sum");
  if (!box || !out) return;
  const how = document.querySelector("[name=delivery_type]:checked")?.value, rule = JSON.parse(box.dataset.rule);
  let goods = 0, loaves = 0;
  for (const q of document.querySelectorAll("[data-price]")) {
    const k = parseInt(q.value, 10) || 0;
    loaves += k; goods += k * q.dataset.price;
  }
  const bike = box.dataset.bikes.split(" ").includes(how);  // the fare is entered later
  const now = loaves && !bike ? String(rule.base + rule.extra * Math.max(0, loaves - rule.covers)) : "";
  if (!box.matches(":disabled") && how && how !== "pickup" && (box.value === "" || (changed && box.value === usual))) box.value = now;
  usual = now;
  const n = x => x.toLocaleString("en-US"), fee = how && how !== "pickup" ? Number(box.value) : 0;
  if (document.getElementById("usual")) document.getElementById("usual").textContent = bike ? "" : loaves ? `Usual fee for ${loaves} ${loaves === 1 ? "loaf" : "loaves"}: ${n(Number(now))} THB.` : "";
  if (document.getElementById("feehelp")) document.getElementById("feehelp").textContent = bike ? "Leave it empty for now and enter it when you know the bike fare. The order shows Fee pending until then."
    : "Change it here for this order only. Leave it empty to use the usual fee.";
  out.textContent = !goods ? "" : bike && box.value === "" ? `Loaves ${n(goods)} + delivery pending = ${n(goods)} THB + bike fee`
    : `Loaves ${n(goods)} + delivery ${n(fee)} = ${n(goods + fee)} THB`;
}
document.addEventListener("change", e => { if (e.target.name === "delivery_type") { delivery(); total(true); } });
document.addEventListener("input", e => { if ("price" in e.target.dataset) total(true); });
document.addEventListener("input", e => { if (e.target.id === "delivery_fee" && e.target.value !== "") total(); });
document.addEventListener("focusout", e => { if (e.target.id === "delivery_fee") total(); });
delivery();
total();

// The bottom menu grows with large text: four in a row, or two rows when a label no longer fits. Pages keep clear of its real height.
const nav = document.querySelector(".nav");
function fitMenu() {
  nav.classList.remove("two");
  const items = [...nav.querySelectorAll("a:not(.wide)")];
  nav.classList.toggle("two", innerWidth < 900 && items.some(a => a.firstElementChild.nextElementSibling.offsetWidth > a.clientWidth - 4));
  document.documentElement.style.setProperty("--bar", `${nav.offsetHeight}px`);
}
if (nav) {
  const watch = new ResizeObserver(fitMenu);
  for (const el of [nav, ...nav.querySelectorAll("a:not(.wide) span")]) watch.observe(el);
}

// Order form: the chosen bake decides which calendar is shown.
function bakeDays(switched) {
  const bake = document.getElementById("bake");
  if (!bake) return;
  const isNew = bake.value === "new", box = document.getElementById("newbake");
  if (box) box.hidden = !isNew;
  const day = isNew ? document.getElementById("new_bake").value : bake.selectedOptions[0].dataset.day;
  for (const n of document.querySelectorAll("[data-had]")) n.hidden = n.dataset.had !== day;
  for (const cal of document.querySelectorAll(".cal")) {
    const on = cal.dataset.bake === day;
    cal.hidden = cal.disabled = !on;
    if (switched) for (const r of cal.querySelectorAll("input")) r.checked = false;
    if (!on) continue;
    const r = cal.querySelector("input:checked"), out = cal.querySelector(".picked");
    out.textContent = r ? `Delivery date: ${r.dataset.text}` : "No delivery date chosen yet.";
    out.classList.toggle("yes", !!r);
  }
}
document.addEventListener("change", e => {
  if (e.target.id === "bake" || e.target.id === "new_bake") bakeDays(true);
  if (e.target.name === "delivery_date") bakeDays();
});
window.addEventListener("pageshow", () => bakeDays());
bakeDays();
lockRows();

// ---- Facebook ----

// Ticks that save themselves.
document.addEventListener("change", async e => {
  const form = e.target.closest("form[data-auto]");
  if (!form) return;
  const say = form.querySelector("[role=status]"), box = e.target;
  try {
    const res = await fetch(form.action, {method: "POST", body: new URLSearchParams(new FormData(form))});
    say.textContent = res.ok ? (box.checked ? box.dataset.on : box.dataset.off) || "" : "Not saved. Reload the page and try again.";
  } catch { say.textContent = "Not saved. Is the app still running?"; }
});

// The key is checked without leaving the page, so it never has to be written back into one.
const keyForm = document.getElementById("keyform");
if (keyForm) {
  const box = document.getElementById("key"), msg = document.getElementById("keymsg"), wait = document.getElementById("keywait"), b = keyForm.querySelector("button");
  const check = async () => {
    const body = new URLSearchParams({key: box.value});
    msg.innerHTML = "";
    wait.hidden = b.hidden = false;
    box.disabled = b.disabled = true;
    box.removeAttribute("aria-invalid");
    let a;
    try { a = await (await fetch("/facebook/key", {method: "POST", body})).json(); }
    catch { a = {html: '<p class="err">Not checked. Is the app still running?</p>'}; }
    if (a.ok) { box.value = ""; location.assign(location.pathname); return; }
    wait.hidden = true;
    box.disabled = b.disabled = false;
    msg.innerHTML = a.html;
    if (a.clear) box.value = "";
    if (a.wait) { b.hidden = true; setTimeout(check, a.wait * 1000); return; }
    box.setAttribute("aria-invalid", "true");
    box.focus();
  };
  keyForm.addEventListener("submit", e => { e.preventDefault(); if (!b.hidden) check(); });
}

const net = document.getElementById("online");
if (net) fetch("/facebook/online").then(r => r.json()).catch(() => ({ok: false})).then(({ok}) => {
  net.className = ok ? "ok" : "err";
  net.textContent = ok ? net.dataset.ok || "This computer is online" : net.dataset.no || "No internet. Connect this computer, then try again.";
});

// A chat on a phone shows its messages or the order. Switching keeps what was typed.
const pair = document.querySelector(".pair");
function showTab(name) {
  pair.dataset.show = name;
  for (const b of document.querySelectorAll(".seg [data-tab]")) b.dataset.tab === name ? b.setAttribute("aria-current", "true") : b.removeAttribute("aria-current");
}
if (pair) {
  showTab(location.hash === "#order" ? "order" : pair.dataset.show);
  document.addEventListener("click", e => {
    const b = e.target.closest("[data-tab]");
    if (b) { showTab(b.dataset.tab); scrollTo(0, 0); }
  });
}

// Correcting a match: the form takes the place of the messages it is about.
function closeMoves() {
  for (const f of document.querySelectorAll("form[data-move]")) f.hidden = true;
  for (const x of document.querySelectorAll("[data-shown]")) x.hidden = false;
}
document.addEventListener("click", e => {
  const b = e.target.closest("[data-moving]");
  if (!b) return;
  const was = b.closest(".grp"), k = b.dataset.moving;
  closeMoves();
  if (!k) return was.querySelector("button[data-moving]")?.focus();
  for (const x of was.querySelectorAll("[data-shown]")) x.hidden = true;
  const form = was.querySelector("form[data-move]");
  form.hidden = false;
  form.querySelector("input[type=checkbox]").focus();
});
document.addEventListener("submit", e => {
  const f = e.target.closest("form[data-move]");
  if (!f) return;
  const bad = !f.querySelector("[type=checkbox]:checked") ? "Tick at least one message." : !f.querySelector("[type=radio]:checked") ? "Choose where to move them." : "";
  const say = f.querySelector(".err");
  say.textContent = bad; say.hidden = !bad;
  if (bad) e.preventDefault();
});
document.addEventListener("click", e => {
  const b = e.target.closest("[data-tap]");
  if (b) for (const x of document.querySelectorAll("[data-tapped]")) x.hidden = x.dataset.tapped !== b.dataset.tap;
});

// The reply box. The app decides what it says; this puts it on the page. Only a press of Send sends.
const reply = document.getElementById("reply"), box = document.getElementById("box");
let sending = false, drafting = null, drafted = Promise.resolve(), baseline = null;
const live = more => fetch("/facebook/live", {method: "POST", body: new URLSearchParams({chat: reply.dataset.chat, token: reply.dataset.token, ...more})}).then(r => r.json());
function putHtml(id, html) {
  const el = document.getElementById(id);
  if (!el || el.dataset.html === html) return;
  el.dataset.html = html;
  el.innerHTML = html;
}
function showReply(r) {
  if (!r || sending) return;
  const was = reply.dataset.state, ok = r.state === "ok";
  putHtml("rleft", r.left);
  if (!(was === "ok" && !r.state) && !(reply.dataset.copied && !r.note)) putHtml("rnote", r.note);  // "Sent" and "Copied" stay until the next typing
  putHtml("racts", r.acts);
  if (!reply.dataset.whole) putHtml("rlabel", r.label);
  const inbox = document.getElementById("inbox"), word = document.getElementById("qasend");
  if (inbox) inbox.hidden = r.inbox;  // the box has its own link then
  if (word) word.textContent = r.mode === "send" ? "Send" : "Send in Messenger";
  box.readOnly = r.state === "sending" || r.state === "unknown";
  reply.dataset.mode = r.mode;
  if (!(was === "ok" && !r.state)) reply.dataset.state = r.state;
  if (ok) {
    clearTimeout(drafting); drafting = null;
    reply.dataset.token = r.next;
    box.value = "";
    baseline = null;
    putHtml("rwrote", "");
    document.getElementById("unsent")?.remove();
  }
}
function saveDraft() {
  clearTimeout(drafting); drafting = null;
  const refused = reply.dataset.state === "other";  // changed text may be tried again, so Send comes back
  if (!reply.dataset.whole || refused) drafted = live({[reply.dataset.whole ? "edited" : "draft"]: box.value}).then(got => { if (refused) showReply(got.reply); }).catch(() => {});
  return drafted;
}
async function sendReply() {
  const err = document.getElementById("rerr");
  err.hidden = !!box.value.trim();
  err.textContent = err.hidden ? "" : "Write a reply first.";
  if (!err.hidden) return box.focus();
  if (sending) return;
  sending = true;
  clearTimeout(drafting); drafting = null;
  const b = document.getElementById("send");
  b.disabled = box.readOnly = true;
  b.textContent = "Sending…";
  putHtml("rnote", "");
  await drafted;
  let answer = null, refused = "";
  try {
    const res = await fetch(`/chats/${reply.dataset.chat}/send`, {method: "POST", body: new URLSearchParams({text: box.value, token: reply.dataset.token})});
    if (res.status === 401) {  // nothing was sent: the phone is locked, or this browser is not signed in
      sending = box.readOnly = b.disabled = false;
      b.textContent = "Send";
      if (!document.getElementById("gate")) { tell(err, `Not sent: this browser is not signed in. ${NEWTAB} to sign in, then come back and press Send.`); err.hidden = false; }
      return;
    }
    if (res.status === 403) refused = await res.text();
    else answer = (await res.json()).reply;
  } catch { /* the app itself did not answer; the next look asks what happened */ }
  sending = false;
  if (answer) showReply(answer);
  else {
    const note = document.createElement("div"), strong = document.createElement("strong");
    note.className = "flag"; note.setAttribute("role", "alert");
    strong.textContent = refused || "We do not know if this was sent";
    note.append(strong);
    if (!refused) {
      const more = document.createElement("p");
      more.textContent = "Levain is not answering. Check that it is running on the computer. Do not send this again until you have looked in Messenger.";
      note.append(more);
      b.textContent = "Checking…";
    }
    document.getElementById("rnote").replaceChildren(note);
    document.getElementById("rnote").dataset.html = "?";
    document.getElementById("racts").dataset.html = "?";
    reply.dataset.state = "unknown";
  }
  if (reply.dataset.state === "ok" || !document.querySelector("#rnote .flag")) box.focus({preventScroll: true});
  else { const f = document.querySelector("#rnote .flag"); f.tabIndex = -1; f.focus(); }
  lookSoon();
}
function typed() {
  document.getElementById("rerr").hidden = true;
  if (reply.dataset.state === "ok" || reply.dataset.copied) { putHtml("rnote", ""); reply.dataset.state = ""; delete reply.dataset.copied; }
  noteNews();
  clearTimeout(drafting);
  drafting = setTimeout(saveDraft, 800);
}
// While something is typed, a new message is said above it. The text stays.
function noteNews() {
  const n = document.getElementById("news");
  if (!n) return;
  if (!baseline || !box.value.trim()) { baseline = {theirs: n.dataset.theirs, ours: n.dataset.ours}; putHtml("rwrote", ""); return; }
  const [theirs, at] = n.dataset.theirs.split(" "), [ours, when] = n.dataset.ours.split(" ");
  const name = document.createElement("i");
  name.textContent = n.dataset.name;
  if (theirs && theirs !== baseline.theirs.split(" ")[0]) putHtml("rwrote", `<div class="note"><p><strong>${name.innerHTML} wrote again at ${at}</strong></p><p>Read the new message before you send.</p></div>`);
  else if (ours && ours !== baseline.ours.split(" ")[0]) putHtml("rwrote", `<div class="note"><p><strong>Your shop replied in Messenger at ${when}</strong></p><p>Read that reply first.</p></div>`);
}
if (reply) {
  for (const id of ["rleft", "rnote", "racts", "rlabel"]) { const el = document.getElementById(id); if (el) el.dataset.html = el.innerHTML; }
  noteNews();
  box.addEventListener("input", typed);
  reply.addEventListener("click", e => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.id === "send") sendReply();
    if (b.id === "copyreply") {
      const err = document.getElementById("rerr"), none = !box.value.trim();
      err.hidden = !none;
      err.textContent = none ? "Write a reply first." : "";
      if (none) return box.focus();
      putHtml("rnote", copyText(box) ? '<p class="ok" role="status">Copied. Now paste it in Messenger.</p>' : '<p role="status">Selected: copy it now.</p>');
      reply.dataset.copied = "1";
    }
    const qa = document.getElementById("qa");
    if (b.dataset.lang) {
      for (const x of qa.querySelectorAll("[data-lang]")) x === b ? x.setAttribute("aria-current", "true") : x.removeAttribute("aria-current");
      fetch("/facebook", {method: "POST", body: new URLSearchParams({do: "lang", lang: b.dataset.lang})}).catch(() => {});
    }
    if (b.dataset.quick && !box.readOnly) {
      const t = JSON.parse(qa.dataset.texts)[qa.querySelector("[data-lang][aria-current]").dataset.lang][b.dataset.quick];
      box.value = box.value.trim() ? `${box.value.trimEnd()}\n\n${t}` : t;
      typed();
    }
  });
  document.querySelector("[data-write]")?.addEventListener("click", () => { box.scrollIntoView({block: "center"}); box.focus({preventScroll: true}); });
  addEventListener("pagehide", () => { if (drafting && !reply.dataset.whole) navigator.sendBeacon("/facebook/live", new URLSearchParams({chat: reply.dataset.chat, draft: box.value})); });
  const list = document.querySelector(".talk");  // on a computer the messages scroll by themselves: start where something is asked, or at the newest
  if (list && innerWidth >= 900) { const ask = list.querySelector(".ask"); list.scrollTop = ask ? ask.offsetTop - list.offsetTop : list.scrollHeight; }
}

// New messages and results appear by themselves. A chat open on a screen also tells the app to check that chat more often,
// until the page is hidden or has not been used for 10 minutes.
const watching = document.getElementById("watch"), AWAY = 600000;
let used = Date.now(), timer = null;
const away = () => document.hidden || Date.now() - used > AWAY;
const unsure = () => ["sending", "unknown"].includes(reply?.dataset.state);
const soon = () => unsure() ? 2000 : watching?.dataset.busy || watching?.dataset.reload ? 1500 : 10000;
function paused() {
  for (const x of document.querySelectorAll("[data-paused]")) x.hidden = !away();
  for (const x of document.querySelectorAll("[data-live]")) x.hidden = away();
}
function lookSoon() { clearTimeout(timer); timer = setTimeout(look, 300); }
// What is being read or typed stays where it is on the screen.
function inPlace(change) {
  const at = reply && (reply.contains(document.activeElement) || reply.getBoundingClientRect().top < innerHeight) ? reply : null;
  const before = at?.getBoundingClientRect().top;
  change();
  if (!at || !at.offsetParent) return;
  const moved = at.getBoundingClientRect().top - before, list = document.querySelector(".talk");
  (innerWidth >= 900 && list ? list : window).scrollBy(0, moved);
}
async function look() {
  try {
    let v;
    if (reply) {
      const got = await live(away() ? {} : {watching: "1"});
      v = got.v;
      inPlace(() => showReply(got.reply));
    } else v = (await (await fetch("/facebook/state")).json()).v;
    if (watching && String(v) !== watching.dataset.v && !document.querySelector("form[data-move]:not([hidden])")) {  // never while messages are being ticked
      if (watching.dataset.reload) return location.reload();
      const fresh = new DOMParser().parseFromString(await (await fetch(location.pathname)).text(), "text/html");
      const heard = document.getElementById("heard"), last = document.getElementById("news")?.dataset.theirs;
      inPlace(() => {
        for (const id of ["fbconn", "fblist", "msgs", "live", "news"]) {
          const now = document.getElementById(id), next = fresh.getElementById(id);
          if (!now || !next) continue;
          if (id === "news") Object.assign(now.dataset, next.dataset);
          else if (now.innerHTML !== next.innerHTML) now.replaceChildren(...next.childNodes);
        }
        if (reply) noteNews();
      });
      const n = document.getElementById("news");
      if (heard && n.dataset.theirs !== last) heard.textContent = `New message from ${n.dataset.name}`;
      const w = fresh.getElementById("watch");
      if (w) {
        watching.dataset.v = w.dataset.v;
        if (w.dataset.busy) watching.dataset.busy = "1"; else delete watching.dataset.busy;
      }
    }
  } catch { /* the app is not running; ask again later */ }
  paused();
  clearTimeout(timer);
  timer = setTimeout(look, soon());
}
if (watching || reply) {
  timer = setTimeout(look, reply ? 300 : soon());
  for (const what of ["pointerdown", "keydown", "wheel", "touchmove"]) addEventListener(what, () => {
    const was = away();
    used = Date.now();
    if (was) lookSoon();
  }, {passive: true});
  document.addEventListener("visibilitychange", () => { if (!document.hidden) { used = Date.now(); lookSoon(); } });
}

// Each step starts at its heading, or at what went wrong.
const first = document.querySelector("main [data-focus]");
if (first) {
  const bad = document.querySelector("main .flag[role=alert]"), to = bad || first;
  to.tabIndex = -1;
  to.focus({preventScroll: !bad});
}

document.addEventListener("change", e => {
  if ("show" in e.target.dataset) for (const x of e.target.form.querySelectorAll(".pin")) x.type = e.target.checked ? "text" : "password";
});
// Setting up the phone: goes on by itself once the phone has opened the address.
if (document.querySelector("[data-phonecheck]")) {
  const poll = setInterval(async () => {
    try { if (!document.hidden && (await (await fetch("/phone/seen")).json()).ok) { clearInterval(poll); location.replace("/phone/setup/3"); } } catch { /* ask again */ }
  }, 3000);
}
// On the computer: a browser that is no longer signed in is told before the page is left, so what was typed stays. On a phone, lock.js does this.
let cleared = false;
window.addEventListener("submit", async e => {
  if (e.defaultPrevented || document.getElementById("gate")) return;
  if (cleared) { cleared = false; return; }
  e.preventDefault();
  const form = e.target, by = e.submitter;
  let out = false;
  try { out = (await fetch("/phone/seen")).status === 401; } catch { /* the browser says that the app is not running */ }
  document.getElementById("signedout")?.remove();
  if (!out) {
    cleared = true;
    form.requestSubmit(by?.form === form ? by : undefined);
    cleared = false;
    return;
  }
  if (form.matches("[data-log]")) dirty = true;
  const flag = document.createElement("div");
  flag.id = "signedout"; flag.className = "flag"; flag.setAttribute("role", "alert");
  flag.innerHTML = "<strong>Not saved: this browser is not signed in</strong><p><a href=\"/\" target=\"_blank\" rel=\"noopener\">Open Levain in a new tab</a> to see how to sign in. Then come back to this tab and save again.</p>";
  (by || form).before(flag);
});
