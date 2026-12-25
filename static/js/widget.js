"use strict";
// The little balance window. It refreshes by itself, takes quick entries, and in Chrome and Edge can float above everything.
(() => {
  const root = $("[data-widget]"), body = $("[data-widget-body]", root), form = $("[data-widget-form]", root), note = $("[data-widget-note]", root);
  const pin = $("[data-pin]", root), away = $(".widget-away");
  const say = (text) => { note.textContent = text; };
  const sad = (text, link, words) => {
    const p = document.createElement("p"); p.className = "soft"; p.textContent = text;
    const a = document.createElement("a"); a.className = "btn line sm"; a.href = link; a.target = "_blank"; a.textContent = words;
    body.replaceChildren(p, a); form.hidden = true; say("");        // an old "added" message would sound like this one was saved
  };
  let gone = false;
  const refresh = async (byItself = true) => {
    try {
      const r = await fetch(root.dataset.widget, { headers: byItself ? { "X-By-Itself": "1" } : {} });
      if (r.status === 423) { gone = true; return sad("Kosha is locked.", "/unlock/", "Unlock"); }
      if (r.redirected) { gone = true; return sad("You're signed out.", "/login/", "Sign in"); }
      if (!r.ok) throw new Error();
      body.innerHTML = await r.text();              // our own page, already escaped by the server
      if (gone) { gone = false; form.hidden = false; }
    } catch { say("Can't reach Kosha right now. This may be out of date."); return; }
    if (note.textContent.startsWith("Can't")) say("");
  };
  setInterval(refresh, 60_000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
  addEventListener("focus", () => refresh());
  koshaNews?.addEventListener("message", () => refresh());

  form.addEventListener("submit", async (e) => {
    e.preventDefault(); e.stopImmediatePropagation();
    const input = $("input[name=text]", form), button = $("button", form);
    if (!input.value.trim() || button.disabled) return;
    button.disabled = true;
    try {
      const r = await fetch(form.action, { method: "POST", body: new FormData(form), headers: { Accept: "application/json" } });
      if (r.status === 423 || r.redirected) return refresh(false);
      const answer = await r.json();
      say(answer.text || answer.error);
      if (r.ok) { input.value = ""; koshaNews?.postMessage("changed"); await refresh(false); }
    } catch { say("That didn't go through. Please try again."); }
    finally { button.disabled = false; }
  }, true);

  if ("documentPictureInPicture" in window) {
    pin.hidden = false;
    pin.addEventListener("click", async () => {
      let small;
      try { small = await documentPictureInPicture.requestWindow({ width: 350, height: 440 }); } catch { return say("Your browser didn't allow that."); }
      const doc = small.document, html = doc.documentElement;
      doc.title = "My balance";
      const link = doc.createElement("link"); link.rel = "stylesheet"; link.href = $("link[rel=stylesheet]").href; doc.head.append(link);
      const mirror = () => { html.className = document.documentElement.className; html.dataset.theme = document.documentElement.dataset.theme; };
      mirror();
      const watch = new MutationObserver(mirror); watch.observe(document.documentElement, { attributes: true });
      doc.body.className = "widget-page"; doc.body.append(root); pin.hidden = true; away.hidden = false;
      small.addEventListener("pagehide", () => { watch.disconnect(); document.body.prepend(root); pin.hidden = false; away.hidden = true; });
    });
  }
})();
