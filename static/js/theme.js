// Loaded in <head> (not deferred) so the saved theme applies before the
// page paints: no flash of the light page for someone who chose dark.
(function () {
  var saved = null;
  try { saved = localStorage.getItem("peerhours-theme"); } catch (e) { /* private mode: just follow the system */ }
  var dark = saved ? saved === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.setAttribute("data-theme", dark ? "dark" : "light");
})();
