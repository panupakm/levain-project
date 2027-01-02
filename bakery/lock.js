"use strict";
// The lock on a phone. It covers the page without leaving it, so that what was typed is still there after the PIN.
// Runs before app.js and shares no names with it. The app decides everything; this only shows and hides.
(() => {
  const $ = id => document.getElementById(id);
  const form = $("g-form"), pin = $("pin");
  if (!form) {  // "The private address works": once a PIN is set, this page asks for it
    document.addEventListener("visibilitychange", async () => {
      if (document.hidden) return;
      try { if ((await (await fetch("/lock/state")).json()).pin) location.replace("/"); } catch { /* no connection */ }
    });
    return;
  }
  const box = $("gate"), given = document.currentScript.dataset.left, whole = !box;  // whole: the app sent only the lock
  const real = window.fetch.bind(window), title = document.title, NET = [...$("g-net").childNodes].map(x => x.cloneNode(true));
  let shut = whole, ends = 0, timer = 0, again = 0, done = false, top = 0, focused = null, last = null, passing = false, asking = false;
  const touched = new Set();

  const ask = async () => {
    try {
      const r = await real("/lock/state", {cache: "no-store", signal: AbortSignal.timeout?.(12000)});
      return r.ok ? await r.json() : null;
    } catch { return null; }
  };
  function arm(left) {
    ends = Date.now() + left * 1000;
    clearTimeout(timer);
    timer = setTimeout(check, left * 1000 + 50);
  }
  const changed = x => x.isConnected && (x.type === "checkbox" || x.type === "radio" ? x.checked !== x.defaultChecked
    : x.tagName === "SELECT" ? ![...x.options].some(o => o.selected && o.defaultSelected) : x.id === "box" ? x.value.trim() : x.value !== x.defaultValue);
  const typed = () => [...touched].some(changed) || [...document.querySelectorAll("main input[type=file]")].some(x => x.files.length);

  function wrong(text) {
    $("e-pin").textContent = text;
    $("e-pin").hidden = !text;
    text ? pin.setAttribute("aria-invalid", "true") : pin.removeAttribute("aria-invalid");
  }
  function waiting(until) {
    $("g-wait").hidden = !until;
    form.hidden = !!until;
    $("g-until").textContent = until || "";
    clearTimeout(again);
    if (until) again = setTimeout(check, 20000);
  }
  function side(forgot) {
    $("g-locked").hidden = forgot;
    $("g-forgot").hidden = !forgot;
    (forgot ? $("g-forgot") : $("g-locked")).querySelector("h1").focus();
  }
  function close(net = false, pressed = false) {
    if (shut) return;
    shut = true;
    done = pressed;
    clearTimeout(timer);
    focused = document.activeElement;
    top = scrollY;
    document.body.classList.add("shut");
    document.title = "Levain";
    $("g-done").hidden = !done;
    $("g-kept").hidden = done || !typed();
    $("g-net").hidden = !net;
    wrong("");
    pin.value = "";
    waiting("");
    box.showModal();
    side(false);
    ask().then(s => { if (s && shut) s.open ? open(s.left) : waiting(s.until); });
  }
  function open(left) {
    if (whole) return location.replace(location.pathname + location.search.replace(/^\?locked=1$/, ""));
    shut = false;
    document.body.classList.remove("shut", "unsure");
    document.title = title;
    pin.value = "";
    box.close();
    clearTimeout(again);
    arm(left);
    scrollTo(0, top);
    $("g-told")?.remove();
    const job = document.querySelector("#job"), kept = typed();
    if (done ? job : kept) {
      const p = document.createElement("p");
      p.id = "g-told"; p.className = "ok"; p.setAttribute("role", "status");
      p.textContent = done ? "Unlocked. Press Done if the step is finished." : "Unlocked. Nothing was saved or sent. Check it, then continue.";
      const at = done ? job : last?.isConnected ? last.closest("table,.row,.field,label") || last : document.querySelector("main h1");
      at ? at.after(p) : document.querySelector("main").prepend(p);
    }
    done = false;
    if (focused?.isConnected) focused.focus({preventScroll: true});
  }
  // Asks whether this phone is still unlocked. Without a connection, only the time decides.
  async function check() {
    if (!shut && Date.now() >= ends) close();
    const s = await ask();
    if (!s) return;
    if (shut) return s.open ? open(s.left) : waiting(s.until);
    s.open ? arm(s.left) : close();
  }

  if (whole) {
    if (location.search === "?locked=1") { $("g-said").hidden = false; history.replaceState(null, "", "/"); }
    check();
  } else {
    arm(Number(given));
    box.addEventListener("cancel", e => e.preventDefault());
    box.addEventListener("close", () => { if (shut) box.showModal(); });  // the phone's Back can close a dialog
    window.fetch = async (url, options) => {
      const r = await real(url, options), body = options?.body;
      if (r.status === 401) close(false, body instanceof URLSearchParams && body.get("now") === "1" && body.get("what") === "done");
      return r;
    };
    document.addEventListener("input", e => {
      if (box.contains(e.target) || "find" in e.target.dataset) return;
      touched.add(e.target);
      last = e.target;
      $("g-told")?.remove();
    });
    // A form that leaves the page asks first: if the phone is locked by then, what was typed would be lost.
    window.addEventListener("submit", async e => {
      if (e.defaultPrevented || e.target === form) return;
      if (passing) { passing = false; return; }
      e.preventDefault();
      if (asking) return;
      asking = true;
      const f = e.target, by = e.submitter, s = await ask();
      asking = false;
      document.getElementById("g-offline")?.remove();
      if (!s?.open && f.matches("[data-log]")) dirty = true;  // app.js took it for saved
      if (!s) {
        const flag = document.createElement("div");
        flag.id = "g-offline"; flag.className = "flag"; flag.setAttribute("role", "alert");
        flag.append(...NET.map(x => x.cloneNode(true)));
        return (by || f).before(flag);
      }
      if (!s.open) return close();
      passing = true;
      f.requestSubmit(by?.form === f ? by : undefined);
      passing = false;
    });
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden) check(); });
  addEventListener("pageshow", async e => {  // Back can bring a whole page out of the browser's memory
    if (!e.persisted) return;
    if (whole) return location.reload();
    if (shut) return check();
    document.body.classList.add("unsure");
    const s = await ask();
    document.body.classList.remove("unsure");
    if (!s) close(true); else if (!s.open) close(); else arm(s.left);
  });
  setInterval(() => { if (!document.hidden && !shut) check(); }, 30000);

  document.addEventListener("click", e => {
    const b = e.target.closest("[data-forgot],[data-back]");
    if (b) side("forgot" in b.dataset);
  });
  form.addEventListener("submit", async e => {
    e.preventDefault();
    const b = form.querySelector("button");
    if (b.disabled) return;
    wrong("");
    $("g-net").hidden = $("g-said").hidden = true;
    b.disabled = true;
    b.textContent = "Checking…";
    let a = null;
    try { a = await (await real("/lock/open", {method: "POST", body: new URLSearchParams({pin: pin.value}), signal: AbortSignal.timeout?.(20000)})).json(); } catch { /* said below */ }
    b.disabled = false;
    b.textContent = "Unlock";
    if (!a) { $("g-net").hidden = false; return; }
    if (a.left) return open(a.left);
    pin.value = "";
    if (a.pin === false) return location.replace("/");
    waiting(a.until);
    if (a.err) { wrong(a.err); pin.focus(); } else $("g-locked").querySelector("h1").focus();
  });
})();
