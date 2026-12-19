// Apply the saved theme before the page paints.
(function () {
  var saved = null;
  try { saved = localStorage.getItem("peerhours-theme"); } catch (e) { /* private mode: just follow the system */ }
  var dark = saved ? saved === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.setAttribute("data-theme", dark ? "dark" : "light");
})();
