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
  if (b.dataset.print) window.print();
});

// Preparation sheet: each change saves itself; the server sends back the row as it now stands.
let queue = Promise.resolve();
function saveRow(tr, what) {
  const box = tr.querySelector("[data-save=done]"), weight = tr.querySelector("[data-save=actual]");
  const form = new URLSearchParams({what, done: box.checked ? "1" : "0"});
  if (tr.dataset.task) form.set("task", tr.dataset.task);
  else { form.set("batch", tr.dataset.batch); form.set("item", tr.dataset.item); form.set("actual", weight.value); }
  const sent = weight && weight.value;
  dirty = true;
  queue = queue.then(async () => {
    let problem = "Not saved. Is the app still running?";
    try {
      const res = await fetch(document.getElementById("sheet").dataset.url, {method: "POST", body: form});
      const page = new DOMParser().parseFromString(await res.text(), "text/html");
      const row = page.getElementById(tr.id);
      if (res.ok && row) {
        for (const id of ["days", "txt"]) document.getElementById(id).replaceWith(page.getElementById(id));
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
  });
}
document.addEventListener("change", e => {
  const what = e.target.dataset.save;
  if (what) saveRow(e.target.closest("tr"), what);
});
document.addEventListener("keydown", e => {  // Enter moves to the next weight
  if (e.key !== "Enter" || e.target.dataset.save !== "actual") return;
  const all = [...document.querySelectorAll("[data-save=actual]")];
  const next = all[all.indexOf(e.target) + 1];
  next ? next.focus() : e.target.blur();
});
