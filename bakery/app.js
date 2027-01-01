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
