"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const remember = (k, v) => { try { v ? localStorage.setItem(k, v) : localStorage.removeItem(k); } catch { /* private mode */ } };
const recall = (k) => { try { return localStorage.getItem(k); } catch { return null; } };

/* ---------- hide amounts, theme ---------- */
const hideButton = $("[data-hide-amounts]");
if (hideButton) {
  const show = () => {
    const on = document.documentElement.classList.contains("hide-amounts");
    hideButton.setAttribute("aria-pressed", on);
    $("[data-shown]", hideButton).hidden = on;
    $("[data-hidden]", hideButton).hidden = !on;
  };
  hideButton.addEventListener("click", () => {
    remember("hide-amounts", document.documentElement.classList.toggle("hide-amounts") ? "1" : "");
    show();
  });
  show();
}
const picker = $("[data-theme-picker]");
if (picker) {
  const now = recall("theme") || "";
  $$("input", picker).forEach((r) => {
    r.checked = r.value === now;
    r.addEventListener("change", () => { remember("theme", r.value); window.koshaTheme(r.value); });
  });
}

/* ---------- small helpers ---------- */
$$("[data-toast]").forEach((t) => {
  $("button", t).addEventListener("click", () => t.remove());
  setTimeout(() => t.remove(), 9000);
});
$$("form[data-sure]").forEach((f) => f.addEventListener("submit", (e) => { if (!confirm(f.dataset.sure)) e.preventDefault(); }));
$$("[data-fill]").forEach((b) => b.addEventListener("click", () => { const box = document.getElementById(b.dataset.fill); box.value = b.dataset.text; box.focus(); }));
$$("form[data-auto] select").forEach((s) => s.addEventListener("change", () => s.form.submit()));
$$("form[method=post]").forEach((f) => f.addEventListener("submit", (e) => {
  if (e.defaultPrevented || f.matches("[data-ask-form]")) return;
  if (f.dataset.sent) { e.preventDefault(); return; }         // no double payments from a double tap
  f.dataset.sent = "1";
  if (f.dataset.busy && e.submitter) e.submitter.textContent = f.dataset.busy + "…";
}));
addEventListener("pageshow", (e) => { if (e.persisted) $$("form[data-sent]").forEach((f) => delete f.dataset.sent); });

/* show a field only when another has a certain value: data-if="country=XX,YY" */
function follow(root = document) {
  $$("[data-if]", root).forEach((el) => {
    const [name, wanted] = el.dataset.if.split("=");
    const inputs = $$(`[name="${name}"]`);
    if (!inputs.length) return;
    const check = () => {
      const chosen = inputs[0].type === "radio" ? inputs.find((i) => i.checked)?.value : inputs[0].value;
      el.hidden = !wanted.split(",").includes(chosen);
    };
    inputs.forEach((i) => i.addEventListener("change", check));
    check();
  });
}
follow();

/* open the row an address points to */
if (location.hash.length > 1) {
  const target = document.getElementById(decodeURIComponent(location.hash.slice(1)));
  if (target?.tagName === "DETAILS") target.open = true;
}

/* ---------- debt slider ---------- */
const live = $("form[data-live]");
if (live) {
  const range = $("input[type=range]", live), out = $("[data-extra]", live);
  const symbol = out.dataset.symbol;
  const indian = symbol === "₹";
  range.addEventListener("input", () => { out.textContent = symbol + Number(range.value).toLocaleString(indian ? "en-IN" : "en-US"); });
  range.addEventListener("change", () => { sessionStorage.setItem("scroll", scrollY); live.submit(); });
}
const saved = sessionStorage.getItem("scroll");
if (saved && live) scrollTo(0, Number(saved));
sessionStorage.removeItem("scroll");

/* ---------- the road to payday ---------- */
const NS = "http://www.w3.org/2000/svg";
const node = (tag, attrs = {}, text) => {
  const n = document.createElementNS(NS, tag);
  for (const k in attrs) n.setAttribute(k, attrs[k]);
  if (text !== undefined) n.textContent = text;
  return n;
};
function niceStep(range) {
  const raw = range / 3 || 1, p = 10 ** Math.floor(Math.log10(raw));
  return [1, 2, 2.5, 5, 10].map((m) => m * p).find((s) => s >= raw);
}
function drawRoad(box) {
  const data = JSON.parse(document.getElementById(box.dataset.chart).textContent);
  const ghost = box.dataset.ghost ? JSON.parse(document.getElementById(box.dataset.ghost).textContent).points : null;
  const pts = data.points;
  const W = Math.max(280, box.clientWidth), H = W < 480 ? 220 : 250;
  const all = pts.concat(ghost || []).map((p) => p.value);
  let hi = Math.max(0, ...all), lo = Math.min(0, ...all);
  if (hi === lo) hi = lo + 1;
  const step = niceStep(hi - lo);
  hi = Math.ceil(hi / step) * step; lo = Math.floor(lo / step) * step;
  const falling = pts.length > 1 && pts[pts.length - 1].value < pts[pts.length - 2].value;
  if (falling && (pts[pts.length - 1].value - lo) / (hi - lo) < 0.17) lo -= step;      // room for the end label below the line
  const short = (v) => {
    const a = Math.abs(v), sign = v < 0 ? "−" : "";
    const inr = data.currency === "INR";
    const s = Math.max(Math.abs(hi), Math.abs(lo)) < 10000 ? a.toLocaleString(inr ? "en-IN" : "en-US") : inr && a >= 1e5 ? +(a / 1e5).toFixed(2) + "L" : a >= 1e6 ? +(a / 1e6).toFixed(2) + "M" : a >= 1000 ? +(a / 1000).toFixed(1) + "K" : a;
    return sign + data.symbol + s;
  };
  const ticks = [];
  for (let v = lo; v <= hi + step / 2; v += step) ticks.push(Math.abs(v) < step / 1e6 ? 0 : v);
  const left = Math.max(...ticks.map((t) => short(t).length)) * 7.2 + 10, right = 18, top = 26, bottom = 28;
  const x = (i) => left + (pts.length < 2 ? (W - left - right) / 2 : (i * (W - left - right)) / (pts.length - 1));
  const y = (v) => top + ((hi - v) * (H - top - bottom)) / (hi - lo);
  const path = (list) => list.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(p.value).toFixed(1)}`).join("");
  const svg = node("svg", { viewBox: `0 0 ${W} ${H}`, height: H, tabindex: 0, "aria-label": "Use the left and right arrow keys to move through the days" });
  ticks.forEach((t) => {
    if (t !== 0) svg.append(node("line", { class: "grid", x1: left, x2: W - right, y1: y(t), y2: y(t) }));
    svg.append(node("text", { x: left - 8, y: y(t) + 4, "text-anchor": "end" }, short(t)));
  });
  if (pts.length > 1) {
    const under = `${path(pts)}L${x(pts.length - 1)} ${y(0)}L${x(0)} ${y(0)}Z`;
    const id = "clip" + Math.random().toString(36).slice(2, 8);
    const defs = node("defs");
    [["a", top, y(0) - top], ["b", y(0), H - bottom - y(0)]].forEach(([s, yy, h]) => { const c = node("clipPath", { id: id + s }); c.append(node("rect", { x: 0, y: yy, width: W, height: Math.max(0, h) })); defs.append(c); });
    svg.append(defs, node("path", { class: "area", d: under, "clip-path": `url(#${id}a)` }), node("path", { class: "below", d: under, "clip-path": `url(#${id}b)` }));
  }
  svg.append(node("line", { class: "zero", x1: left, x2: W - right, y1: y(0), y2: y(0) }));
  if (ghost) svg.append(node("path", { class: "ghost", d: path(ghost) }));
  svg.append(node("path", { class: "line", d: path(pts) }));
  const every = Math.max(1, Math.ceil(pts.length / (W < 480 ? 4 : 6)));
  pts.forEach((p, i) => {
    if (i === pts.length - 1 || (i % every === 0 && pts.length - 1 - i >= every * 0.7)) svg.append(node("text", { x: x(i), y: H - 6, "text-anchor": i === 0 ? "start" : i === pts.length - 1 ? "end" : "middle" }, p.short));
    if (p.dues.length) svg.append(node("circle", { class: "mark", cx: x(i), cy: y(p.value), r: 4.5 }));
  });
  const last = pts[pts.length - 1];
  svg.append(node("circle", { class: `mark end-dot ${last.value < 0 ? "bad" : ""}`, cx: x(pts.length - 1), cy: y(last.value), r: 5.5 }));
  const end = node("text", { class: "end amt", x: x(pts.length - 1) + 6, y: falling ? y(last.value) + 23 : Math.max(16, y(last.value) - 13), "text-anchor": "end" }, last.text);
  svg.append(end);
  const cross = node("line", { class: "cross", y1: top - 6, y2: H - bottom, visibility: "hidden" });
  svg.append(cross);
  const tip = document.createElement("div");
  tip.className = "tip"; tip.hidden = true;
  let at = -1;
  const go = (i) => {
    at = Math.max(0, Math.min(pts.length - 1, i));
    const p = pts[at];
    cross.setAttribute("x1", x(at)); cross.setAttribute("x2", x(at)); cross.setAttribute("visibility", "visible");
    tip.replaceChildren();
    const line = (tag, a, b) => { const el = document.createElement(tag); el.append(a); if (b !== undefined) { const s = document.createElement("span"); s.className = "amt"; s.textContent = b; el.append(s); } tip.append(el); };
    const strong = document.createElement("strong"); strong.className = "amt"; strong.textContent = p.text; tip.append(strong);
    line("div", p.label[0].toUpperCase() + p.label.slice(1));
    if (ghost) line("div", "Without it", ghost[at].text);
    p.dues.slice(0, 5).forEach((d) => line("div", d.name, d.text));
    tip.hidden = false;
    const scale = box.clientWidth / W, px = x(at) * scale, w = tip.offsetWidth;
    tip.style.left = (px + 14 + w > box.clientWidth ? Math.max(0, px - w - 14) : px + 14) + "px";
    tip.style.top = "0px";
  };
  const away = () => { tip.hidden = true; cross.setAttribute("visibility", "hidden"); };
  svg.addEventListener("pointermove", (e) => { const r = svg.getBoundingClientRect(); const px = ((e.clientX - r.left) * W) / r.width; go(Math.round(((px - left) * (pts.length - 1)) / (W - left - right || 1))); });
  svg.addEventListener("pointerleave", away); svg.addEventListener("blur", away);
  svg.addEventListener("focus", () => svg.matches(":focus-visible") && go(0));
  svg.addEventListener("keydown", (e) => { const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key]; if (d) { e.preventDefault(); go(at + d); } });
  box.replaceChildren(svg, tip);
}
$$("[data-chart]").forEach((box) => {
  let width = 0;
  new ResizeObserver(() => { if (box.clientWidth && box.clientWidth !== width) { width = box.clientWidth; drawRoad(box); } }).observe(box);
});

/* ---------- ask ---------- */
const askForm = $("[data-ask-form]");
if (askForm) {
  const talk = $("[data-talk]"), input = $("#question"), button = $("button", askForm);
  const amounts = /(−?(?:₹|\$|£|€|A\$|C\$|S\$|AED |¥|₦|KSh |R\$? |₱|Rp |৳|Rs )\d[\d,]*(?:\.\d{2})?)/;
  const said = (text, mine) => {
    const p = document.createElement("p");
    p.className = "said" + (mine ? " me" : "");
    text.split(amounts).forEach((part, i) => { if (i % 2) { const s = document.createElement("span"); s.className = "amt"; s.textContent = part; p.append(s); } else p.append(part); });
    talk.append(p);
    p.scrollIntoView({ block: "center", behavior: "smooth" });
    return p;
  };
  const ask = async (question) => {
    if (!question || button.disabled) return;
    said(question, true);
    input.value = ""; button.disabled = true;
    const wait = said("", false); wait.classList.add("wait");
    let reply = "Something went wrong on the way. Please try again.";
    try {
      const body = new FormData(askForm); body.set("question", question);
      const r = await fetch(askForm.action || location.href, { method: "POST", body, headers: { Accept: "application/json" } });
      if (r.ok) reply = (await r.json()).answer;
      else if (r.status === 429) reply = await r.text();
    } catch { reply = "You seem to be offline. Try again when you're connected."; }
    wait.remove(); said(reply, false);
    button.disabled = false; input.focus({ preventScroll: true });
  };
  askForm.addEventListener("submit", (e) => { e.preventDefault(); ask(input.value.trim()); });
  $$("[data-ask]").forEach((b) => b.addEventListener("click", () => ask(b.dataset.ask)));
  const last = talk.lastElementChild;
  if (last && talk.children.length > 2) last.scrollIntoView({ block: "center" });
}

if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});

/* ---------- your balance: the small window, and pages that keep up with it ---------- */
const koshaNews = "BroadcastChannel" in window ? new BroadcastChannel("kosha") : null;
document.addEventListener("click", (e) => {
  const link = e.target.closest("[data-popout]");
  if (!link || e.ctrlKey || e.metaKey || e.shiftKey || matchMedia("(max-width: 860px)").matches) return;      // on a phone it's an ordinary page
  if (window.open(link.href, "kosha-widget", "popup,width=360,height=500")) { e.preventDefault(); $("#purse")?.hidePopover?.(); }
});
const purse = $("[data-purse]");
if (purse && koshaNews) koshaNews.addEventListener("message", async (e) => {
  if (e.data === "locked") return;
  const typing = $$("input:not([type=hidden],[type=checkbox],[type=radio]), textarea").some((i) => i.value && i.value !== i.defaultValue);
  if ($("[data-home]") && !typing) return location.reload();
  if ($("[data-home]")) {                       // someone is typing: refresh only the parts they're not typing in
    const page = await fetch(location.href, { headers: { "X-By-Itself": "1" } }).then((r) => (r.ok && !r.redirected ? r.text() : "")).catch(() => "");
    const fresh = new DOMParser().parseFromString(page, "text/html");
    for (const part of ["[data-home]", "#balance"]) {
      const old = $(part), now = fresh.querySelector(part);
      if (old && now && !$$("input", old).some((i) => i.value && i.value !== i.defaultValue && i.type !== "hidden")) old.replaceWith(document.adoptNode(now));
    }
  }
  const r = await fetch(purse.dataset.purse, { headers: { "X-By-Itself": "1" } }).catch(() => null);
  if (r?.ok && !r.redirected) purse.innerHTML = await r.text();
});

document.addEventListener("focusin", (e) => {        // moving on with the Tab key closes the panel
  const panel = $("#purse");
  if (panel?.matches(":popover-open") && !panel.contains(e.target) && !e.target.closest(".purse")) panel.hidePopover();
});

/* ---------- signing in ---------- */
$$("[data-peek]").forEach((b) => {
  const input = document.getElementById(b.dataset.peek);
  b.hidden = false;
  b.addEventListener("click", () => {
    const show = input.type === "password";
    input.type = show ? "text" : "password";
    b.textContent = show ? "Hide" : "Show"; b.setAttribute("aria-pressed", show);
  });
});
// Back from a link in Supabase's email: the proof is in the address. Take it out of there, and hand it to the server.
const linkForm = $("[data-from-link]");
if (linkForm && location.hash.includes("access_token=")) {
  const token = new URLSearchParams(location.hash.slice(1)).get("access_token");
  history.replaceState(null, "", location.pathname);
  linkForm.elements.token.value = token;
  linkForm.submit();
}
// On Android, Chrome can read the code from the SMS and fill it in.
const smsCode = $("[data-sms-code]");
if (smsCode && "OTPCredential" in window) navigator.credentials.get({ otp: { transport: ["sms"] } }).then((c) => { if (c?.code) smsCode.value = c.code; }).catch(() => {});

/* ---------- app lock: hide the page when nobody has touched it for 5 minutes ---------- */
if (document.body.dataset.lock) {
  let touched = Date.now(), told = Date.now();
  const lock = () => { if (!$("[data-locked]")) location.href = `${document.body.dataset.lock}?next=${encodeURIComponent(location.pathname + location.search)}`; };
  const lockIfOld = () => { if (Date.now() - touched > 5 * 60_000 + 2000) lock(); };
  if ($("[data-locked]")) koshaNews?.postMessage("locked");          // every other open page hides too
  koshaNews?.addEventListener("message", (e) => { if (e.data === "locked") lock(); });
  const touch = () => {
    lockIfOld();
    touched = Date.now();
    if (touched - told > 90_000) { told = touched; fetch(document.body.dataset.awake).then((r) => { if (r.status === 423) lock(); }).catch(() => {}); }
  };
  ["pointerdown", "keydown", "scroll", "pointermove"].forEach((e) => addEventListener(e, touch, { passive: true }));
  setInterval(lockIfOld, 10_000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) lockIfOld(); });
}

/* ---------- alerts on this device ---------- */
const pushBox = $("[data-push]");
if (pushBox) (async () => {
  const button = $("button", pushBox), words = $("span", button), hint = $("[role=status]", pushBox);
  const apple = /iPhone|iPad|iPod/.test(navigator.userAgent), installed = navigator.standalone === true || matchMedia("(display-mode: standalone)").matches;
  if (apple && !installed) { hint.textContent = "On an iPhone, first add Kosha to your Home Screen (Share, then Add to Home Screen) and open it from there."; return; }
  if (!pushBox.dataset.push || !("serviceWorker" in navigator) || !("PushManager" in window)) { hint.textContent = "This browser can't show alerts here."; return; }
  const post = (url, data) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json", "X-CSRFToken": $("[name=csrfmiddlewaretoken]").value }, body: JSON.stringify(data) });
  const reg = await navigator.serviceWorker.ready;
  let sub = await reg.pushManager.getSubscription();
  let on = Boolean(sub) && "on" in pushBox.dataset;               // the browser may still hold the last person's
  const show = () => { words.textContent = on ? "Alerts are on for this device. Turn off" : "Turn on alerts on this device"; button.disabled = false; };
  show();
  button.addEventListener("click", async () => {
    button.disabled = true; hint.textContent = "";
    try {
      if (on) { await post(pushBox.dataset.unsubscribe, { endpoint: sub.endpoint }); await sub.unsubscribe(); sub = null; on = false; }
      else {
        if (sub) { await sub.unsubscribe(); sub = null; }
        if ((await Notification.requestPermission()) !== "granted") { hint.textContent = "Your browser is blocking alerts from Kosha. Allow them in its settings, then try again."; return; }
        const key = Uint8Array.from(atob(pushBox.dataset.push.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
        hint.textContent = "Asking your browser…";
        const slow = new Promise((_, no) => setTimeout(no, 20_000));     // some browsers never answer
        const made = await Promise.race([reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key }), slow]);
        const r = await post(pushBox.dataset.subscribe, made.toJSON());
        if (!r.ok) { await made.unsubscribe(); hint.textContent = r.status === 400 ? (await r.json()).error : "That didn't work. Please try again."; return; }
        sub = made; on = true;
        hint.textContent = (await r.json()).sent ? "We've sent you a first one." : "On, but the first alert couldn't be sent. Kosha will keep trying each morning.";
      }
    } catch { hint.textContent = "Your browser couldn't turn alerts on. Try again in a minute."; }
    finally { show(); }
  });
})();
