// Runs before the page is drawn, so there is no flash of the wrong theme or of hidden amounts.
(() => {
  const root = document.documentElement;
  let theme = null, hide = null;
  try { theme = localStorage.getItem("theme"); hide = localStorage.getItem("hide-amounts"); } catch { /* private mode */ }
  const dark = matchMedia("(prefers-color-scheme: dark)");
  const paint = (choice) => { root.dataset.theme = choice || (dark.matches ? "dark" : "light"); };
  paint(theme);
  dark.addEventListener("change", () => { let t = null; try { t = localStorage.getItem("theme"); } catch {} paint(t); });
  root.classList.toggle("hide-amounts", hide === "1");
  window.koshaTheme = paint;
})();
