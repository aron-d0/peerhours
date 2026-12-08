// Light/dark for the architecture page; shares the app's saved choice.
(function () {
  var saved = null;
  try { saved = localStorage.getItem("peerhours-theme"); } catch (e) { /* ignore */ }
  var dark = saved ? saved === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.setAttribute("data-theme", dark ? "dark" : "light");
  document.addEventListener("DOMContentLoaded", function () {
    var button = document.querySelector("[data-theme-toggle]");
    if (!button) return;
    button.addEventListener("click", function () {
      var next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      try { localStorage.setItem("peerhours-theme", next); } catch (e) { /* ignore */ }
    });
  });
})();
