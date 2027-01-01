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
    const t = document.getElementById(b.dataset.copy);
    t.focus(); t.select();
    // execCommand also works over plain http on the phone, where navigator.clipboard is absent.
    b.textContent = document.execCommand("copy") ? "Copied" : "Selected: copy it now";
  }
  if (b.dataset.tick) {
    b.disabled = true;
    const tr = document.getElementById(b.dataset.tick);
    tr.querySelector("[data-save=done]").checked = true;
    saveRow(tr, "done");
  }
  if (b.dataset.print) window.print();
});

// Preparation sheet: each change saves itself; the server sends back the row as it now stands.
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
        for (const id of ["days", "txt", "next"]) document.getElementById(id)?.replaceWith(page.getElementById(id));
        // One finished step moves the others, so refresh them too, except a row being typed in or not saved.
        for (const old of tr.dataset.step ? document.querySelectorAll("tr[data-step], tr[data-live]") : []) {
          const fresh = page.getElementById(old.id);
          if (old.id !== tr.id && fresh && !old.contains(document.activeElement) && !old.querySelector("[data-failed]")) old.replaceWith(fresh);
        }
        const now = document.getElementById(tr.id);
        if (!weight || now.querySelector("[data-save=actual]").value === sent) {  // not retyped meanwhile
          const focus = now.contains(document.activeElement) && document.activeElement.dataset.save;
          now.replaceWith(row);
          if (focus) row.querySelector(`[data-save=${focus}]`).focus();
        }
        dirty = !!document.querySelector("[data-failed]");
        return;
      }
      problem = "Not saved. " + (page.querySelector(".flag[role=alert]")?.textContent || "Reload the page and try again.");
    } catch { /* the app could not be reached */ }
    const now = document.getElementById(tr.id);
    now.querySelector("[data-failed]")?.remove();
    const msg = document.createElement("small"), again = document.createElement("button");
    msg.className = "tag"; msg.dataset.failed = "1"; msg.setAttribute("role", "alert"); msg.textContent = problem + " ";
    again.className = "quiet"; again.type = "button"; again.textContent = "Try again";
    again.onclick = () => saveRow(now, what);
    msg.append(again);
    now.cells[0].append(msg);
    document.querySelectorAll("[data-tick]").forEach(b => { b.disabled = false; });
    if (tr.dataset.step) now.scrollIntoView({block: "center"});  // it may have been pressed in "Next up"
  });
}
document.addEventListener("change", e => {
  const what = e.target.dataset.save;
  if (what) saveRow(e.target.closest("tr"), what);
});
document.addEventListener("keydown", e => {  // Enter moves to the next weight
  if (e.key !== "Enter" || e.target.dataset.save !== "actual" || e.target.tagName === "TEXTAREA") return;
  const all = [...document.querySelectorAll("[data-save=actual]")];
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
  if (how && how !== "pickup" && (box.value === "" || (changed && box.value === usual))) box.value = now;
  usual = now;
  const n = x => x.toLocaleString("en-US"), fee = how && how !== "pickup" ? Number(box.value) : 0;
  document.getElementById("usual").textContent = bike ? "" : loaves ? `Usual fee for ${loaves} ${loaves === 1 ? "loaf" : "loaves"}: ${n(Number(now))} THB.` : "";
  document.getElementById("feehelp").textContent = bike ? "Leave it empty for now and enter it when you know the bike fare. The order shows Fee pending until then."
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
