"use strict";
// Only loaded by start.py --dev: refreshes the page after the app reloads.
(() => {
  const run = document.currentScript.dataset.run;
  let typed = false;
  document.addEventListener("input", () => { typed = true; });
  const timer = setInterval(async () => {
    let now;
    try { now = await (await fetch("/dev/run")).text(); } catch { return; }  // app is restarting
    if (now === run) return;
    clearInterval(timer);
    if (!typed) return location.reload();
    const b = document.createElement("button");  // keep what was typed until the user is ready
    b.type = "button";
    b.textContent = "Code changed. Refresh";
    b.style.cssText = "position:fixed;right:16px;bottom:16px;z-index:9";
    b.onclick = () => location.reload();
    document.body.append(b);
  }, 700);
})();
