(function () {
  var saved = null;
  var savedOpacity = null;
  try {
    saved = localStorage.getItem("blog-theme");
    savedOpacity = localStorage.getItem("blog-bg-opacity");
  } catch (e) {}
  var prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
  var theme = saved === "dark" || saved === "light" ? saved : (prefersDark ? "dark" : "light");
  document.documentElement.dataset.theme = theme;
  var pct = Number(savedOpacity);
  if (!Number.isFinite(pct) || savedOpacity === null || savedOpacity === "") pct = 12;
  pct = Math.max(0, Math.min(40, Math.round(pct)));
  document.documentElement.style.setProperty("--bg-opacity", (pct / 100).toFixed(2));
  var meta = document.querySelector('meta[name="theme-color"]');
  if (meta) {
    meta.setAttribute("content", theme === "dark" ? "#0b1020" : "#f6f8fc");
  }
})();
