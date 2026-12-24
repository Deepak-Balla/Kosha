"use strict";
// Turns the plain onboarding form into a conversation: one question at a time, tap an answer to change it.
(() => {
  const form = document.querySelector("form.hello");
  const steps = [...form.querySelectorAll("[data-step]")];
  const bar = form.querySelector(".track i");
  const symbols = JSON.parse(document.getElementById("symbols").textContent);
  const val = (name) => form.querySelector(`[name="${name}"]:checked`)?.value ?? form.querySelector(`[name="${name}"]:not([type=radio],[type=checkbox])`)?.value ?? "";
  const hadErrors = Boolean(form.querySelector(".note.warn"));

  try { form.timezone.value ||= Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch { /* the server has a default */ }
  if (!hadErrors) {
    const guess = { "Asia/Kolkata": "IN", "Asia/Calcutta": "IN", "Europe/London": "GB" }[form.timezone.value] || (form.timezone.value.startsWith("America/") ? "US" : form.timezone.value ? "XX" : "IN");
    form.querySelector(`[name=country][value=${guess}]`).checked = true;
    form.querySelectorAll("[name=country], [name=pay_rhythm]").forEach((i) => i.dispatchEvent(new Event("change")));
  }

  const paint = () => {
    const sym = val("country") === "XX" ? symbols[val("currency")] : symbols[val("country")];
    form.querySelectorAll("[data-sym]").forEach((s) => { s.textContent = sym; s.parentElement.style.setProperty("--sym", sym.length); });
    form.querySelector("[data-name]").textContent = val("name") ? `, ${val("name").trim().split(" ")[0]}` : "";
  };
  form.addEventListener("input", paint); form.addEventListener("change", paint); paint();
  if (hadErrors) return;       // show everything so they can see what to fix

  form.classList.add("live");
  const words = (step) => {
    const picked = [...step.querySelectorAll("input:checked")].filter((i) => !i.closest("[hidden]")).map((i) => i.closest("label").textContent.trim());
    const typed = [...step.querySelectorAll("input:not([type=radio],[type=checkbox]), select")].filter((i) => i.value && !i.closest("[hidden]")).map((i) => {
      if (i.tagName === "SELECT") return i.selectedOptions[0].textContent;
      if (i.dataset.amount !== undefined) return i.previousElementSibling.textContent + i.value;
      return i.type === "date" ? new Date(i.value + "T00:00").toLocaleDateString(undefined, { day: "numeric", month: "long" }) : i.value;
    });
    return picked.concat(typed).join(", ");
  };
  const problem = (step) => {
    for (const i of step.querySelectorAll("input:not([type=radio],[type=checkbox])")) {
      if (i.closest("[hidden]")) continue;
      if (i.required && !i.value.trim()) return [i, i.dataset.amount !== undefined ? "A rough number is fine, even 0 for the balance." : "Please fill this in."];
      if (i.dataset.amount !== undefined && i.value && !/^[^\d-]*-?[\d.,\s]+k?$/i.test(i.value)) return [i, "Just the number, like 1500."];
      if (i.type === "date" && !i.value) return [i, "Pick a date."];
    }
    return null;
  };
  const complain = (step, bad) => {
    let p = step.querySelector(".errors");
    if (!p) { p = document.createElement("p"); p.className = "errors"; p.setAttribute("role", "alert"); step.querySelector(".reply").append(p); }
    p.textContent = bad[1]; bad[0].focus();
  };
  let furthest = 0;
  const open = (n, focus = true) => {
    furthest = Math.max(furthest, n);
    steps.forEach((s, i) => { s.classList.toggle("open", i === n); s.classList.toggle("past", i < n); });
    bar.style.width = `${((n + 0.4) / steps.length) * 100}%`;
    const s = steps[n];
    if (focus) s.querySelector("input:not([type=radio],[type=checkbox])")?.focus({ preventScroll: true });
    if (n) s.scrollIntoView({ block: "center", behavior: "smooth" });
  };
  const finish = (n, text) => {
    const step = steps[n];
    let b = step.querySelector(".answer");
    if (!b) { b = document.createElement("button"); b.type = "button"; b.className = "answer"; b.title = "Change this"; b.addEventListener("click", () => open(n)); step.append(b); }
    b.textContent = text;
    open(n + 1);
  };
  steps.forEach((step, n) => {
    const next = step.querySelector("[data-next]");
    next?.addEventListener("click", () => {
      const bad = problem(step);
      if (bad) return complain(step, bad);
      step.querySelector(".errors")?.remove();
      finish(n, words(step) || next.dataset.none || "Skip");
    });
    step.querySelector("[data-skip]")?.addEventListener("click", (e) => {
      step.querySelectorAll("input").forEach((i) => { i.value = ""; });
      finish(n, e.currentTarget.dataset.skip);
    });
    step.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.tagName === "INPUT" && next) { e.preventDefault(); next.click(); } });
  });
  form.addEventListener("submit", (e) => {
    const n = steps.findIndex((s) => problem(s));
    if (n >= 0) { e.preventDefault(); e.stopImmediatePropagation(); open(n); complain(steps[n], problem(steps[n])); }
  }, true);
  open(0, false);
})();
