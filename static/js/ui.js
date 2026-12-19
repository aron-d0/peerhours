// Shared browser helpers: API calls, toasts, confirm dialogs, form errors.
// Every page script uses window.PH instead of repeating these.
(function () {
  "use strict";

  /** Call our API. Resolves with the JSON body; rejects with an Error that has .status and .fields. */
  async function api(path, options) {
    options = options || {};
    const init = { method: options.method || "GET", headers: { Accept: "application/json" }, credentials: "same-origin" };
    if (options.body !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(options.body);
    }
    let response;
    try {
      response = await fetch("/api" + path, init);
    } catch (networkError) {
      const error = new Error("Can't reach PeerHours. Check your connection and try again.");
      error.status = 0;
      throw error;
    }
    if (response.status === 204) return null;
    let data = null;
    try { data = await response.json(); } catch (e) { data = null; }
    if (!response.ok) {
      if (response.status === 401 && !options.allow401) {
        window.location.href = "/login?next=" + encodeURIComponent(window.location.pathname);
      }
      const error = new Error((data && data.error) || "Something went wrong (" + response.status + ").");
      error.status = response.status;
      error.fields = (data && data.fields) || {};
      throw error;
    }
    return data;
  }

  function toast(message, kind) {
    let holder = document.querySelector(".toasts");
    if (!holder) {
      holder = document.createElement("div");
      holder.className = "toasts";
      holder.setAttribute("role", "status");
      holder.setAttribute("aria-live", "polite");
      document.body.appendChild(holder);
    }
    const item = document.createElement("div");
    item.className = "toast" + (kind === "error" ? " error" : "");
    item.textContent = message;
    holder.appendChild(item);
    setTimeout(function () { item.remove(); }, kind === "error" ? 6000 : 3500);
  }

  /** A themed confirm dialog (never the browser's confirm()). Resolves true/false, or the typed text when askText is set. */
  function confirmDialog(opts) {
    return new Promise(function (resolve) {
      const dialog = document.createElement("dialog");
      dialog.setAttribute("aria-labelledby", "confirm-title");
      dialog.innerHTML =
        '<h2 id="confirm-title"></h2><p class="confirm-body"></p>' +
        (opts.askText ? '<div class="field"><label for="confirm-text"></label><input id="confirm-text" maxlength="200"><span class="field-error" hidden></span></div>' : "") +
        '<div class="actions"><button type="button" class="btn" data-ok></button><button type="button" class="btn secondary" data-cancel>Go back</button></div>';
      dialog.querySelector("h2").textContent = opts.title;
      dialog.querySelector(".confirm-body").textContent = opts.body || "";
      const ok = dialog.querySelector("[data-ok]");
      ok.textContent = opts.confirmLabel || "Yes";
      if (opts.danger) ok.classList.add("danger");
      if (opts.askText) dialog.querySelector("label").textContent = opts.askText;
      document.body.appendChild(dialog);
      dialog.showModal();
      function close(value) { dialog.close(); dialog.remove(); resolve(value); }
      ok.addEventListener("click", function () {
        if (opts.askText) {
          const value = dialog.querySelector("input").value.trim();
          if (opts.minText && value.length < opts.minText) {
            const err = dialog.querySelector(".field-error");
            err.textContent = "Please write at least " + opts.minText + " characters.";
            err.hidden = false;
            return;
          }
          close(value);
        } else {
          close(true);
        }
      });
      dialog.querySelector("[data-cancel]").addEventListener("click", function () { close(false); });
      dialog.addEventListener("cancel", function (e) { e.preventDefault(); close(false); });
    });
  }

  /** Show per-field messages from a 400 response under the matching inputs. */
  function showErrors(form, error) {
    clearErrors(form);
    const summary = form.querySelector(".form-error");
    if (summary) summary.textContent = error.message;
    const fields = error.fields || {};
    let first = null;
    Object.keys(fields).forEach(function (name) {
      const input = form.querySelector('[name="' + name + '"]');
      const field = input ? input.closest(".field") : form.querySelector('[data-field="' + name + '"]');
      if (!field) return;
      field.classList.add("invalid");
      const message = document.createElement("span");
      message.className = "field-error";
      message.id = "err-" + name;
      message.textContent = fields[name];
      field.appendChild(message);
      if (input) {
        input.setAttribute("aria-invalid", "true");
        input.setAttribute("aria-describedby", message.id);
        first = first || input;
      }
    });
    if (first) first.focus();
  }

  function clearErrors(form) {
    form.querySelectorAll(".field-error").forEach(function (el) { if (!el.closest("dialog")) el.remove(); });
    form.querySelectorAll(".invalid").forEach(function (el) { el.classList.remove("invalid"); });
    form.querySelectorAll("[aria-invalid]").forEach(function (el) { el.removeAttribute("aria-invalid"); el.removeAttribute("aria-describedby"); });
    const summary = form.querySelector(".form-error");
    if (summary) summary.textContent = "";
  }

  /** Run an async action with the button showing a spinner and disabled meanwhile (no double submits). */
  async function busy(button, work) {
    if (!button || button.getAttribute("aria-busy") === "true") return;
    button.setAttribute("aria-busy", "true");
    button.disabled = true;
    try { return await work(); } finally { button.removeAttribute("aria-busy"); button.disabled = false; }
  }

  function el(tag, attrs, children) {
    const node = document.createElement(tag);
    Object.entries(attrs || {}).forEach(function ([key, value]) {
      if (value === null || value === undefined || value === false) return;
      if (key === "text") node.textContent = value;
      else if (key === "className") node.className = value;
      else if (key.startsWith("data-") || key.startsWith("aria-") || ["href", "type", "role", "id", "title", "for", "datetime", "value", "name"].includes(key)) node.setAttribute(key, value);
      else node[key] = value;
    });
    (children || []).forEach(function (child) { if (child !== null && child !== undefined) node.append(child); });
    return node;
  }

  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  function dateParts(iso) {
    const [y, m, d] = iso.split("-").map(Number);
    const date = new Date(y, m - 1, d);
    return { day: d, month: MONTHS[m - 1], weekday: DAYS[date.getDay()], year: y };
  }

  function formToObject(form) {
    const data = {};
    new FormData(form).forEach(function (value, key) { data[key] = typeof value === "string" ? value.trim() : value; });
    return data;
  }

  // Times of day as "HH:MM" (what the API takes) and "1:30 PM" (what people read).
  function clock(minutes) { return String(Math.floor(minutes / 60)).padStart(2, "0") + ":" + String(minutes % 60).padStart(2, "0"); }
  function label(minutes) { const h = Math.floor(minutes / 60); return (h % 12 || 12) + ":" + String(minutes % 60).padStart(2, "0") + (h < 12 ? " AM" : " PM"); }

  /** A <select> of times every 15 minutes from `from` to `to` (minutes after midnight): no typing. */
  function timeSelect(attrs, from, to, minutes) {
    const select = el("select", attrs);
    for (let m = from; m <= to; m += 15) select.append(el("option", { value: clock(m), text: label(m) }));
    if (minutes !== undefined) setTime(select, minutes);
    return select;
  }

  /** Select a time; a saved time that isn't on the list (say 9:10) is added so it still shows. */
  function setTime(select, minutes) {
    const value = typeof minutes === "number" ? clock(minutes) : minutes;
    if (!Array.from(select.options).some(function (o) { return o.value === value; })) {
      const [h, m] = value.split(":").map(Number);
      select.append(el("option", { value: value, text: label(h * 60 + m) }));
    }
    select.value = value;
  }

  /** A refusal shown right under the buttons that caused it (replaces the previous one there). */
  function actionError(button, message) {
    const note = el("p", { className: "form-error action-error", role: "alert", text: message });
    const cell = button.closest("td");
    if (cell) {
      // In a table row: keep it inside the same cell, under the buttons.
      cell.querySelectorAll(".action-error").forEach(function (node) { node.remove(); });
      cell.append(note);
      return;
    }
    const row = button.closest(".actions") || button.parentElement;
    row.parentElement.querySelectorAll(":scope > .action-error").forEach(function (node) { node.remove(); });
    row.insertAdjacentElement("afterend", note);
  }

  function initTabs(root) {
    const tabs = Array.from(root.querySelectorAll('[role="tab"]'));
    function select(tab) {
      tabs.forEach(function (t) {
        const on = t === tab;
        t.setAttribute("aria-selected", on ? "true" : "false");
        t.tabIndex = on ? 0 : -1;
        document.getElementById(t.getAttribute("aria-controls")).hidden = !on;
      });
      // Remember the tab in the address (#tab-users), so a refresh or Back keeps your place.
      history.replaceState(null, "", "#" + tab.id);
      tab.dispatchEvent(new CustomEvent("tab:shown", { bubbles: true }));
    }
    const remembered = tabs.find(function (t) { return "#" + t.id === location.hash; });
    // After the page script has set up its tab listeners, reopen the remembered tab.
    if (remembered) setTimeout(function () { select(remembered); }, 0);
    tabs.forEach(function (tab, index) {
      tab.addEventListener("click", function () { select(tab); });
      tab.addEventListener("keydown", function (e) {
        if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
        const next = tabs[(index + (e.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length];
        next.focus();
        select(next);
      });
    });
  }

  // Character counters for any textarea/input with data-count.
  function initCounters() {
    document.querySelectorAll("[data-count]").forEach(function (input) {
      const counter = document.createElement("span");
      counter.className = "counter";
      counter.setAttribute("aria-live", "polite");
      input.insertAdjacentElement("afterend", counter);
      function update() { counter.textContent = input.value.length + " / " + input.maxLength; }
      input.addEventListener("input", update);
      update();
    });
  }

  // Show / hide password: an eye button inside every password box. The
  // password is only shown while the person asks for it, and is masked
  // again before the form is sent (so the browser never saves it as text).
  const EYE = '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>';
  const EYE_OFF = '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10.6 5.1A10.8 10.8 0 0 1 12 5c6.4 0 10 7 10 7a17.6 17.6 0 0 1-3.2 4.2M6.6 6.6C3.9 8.4 2 12 2 12s3.6 7 10 7a9.7 9.7 0 0 0 5.4-1.6"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/><path d="M2 2l20 20"/></svg>';
  function addRevealButtons(root) {
    root.querySelectorAll('input[type="password"]').forEach(function (input) {
      if (input.closest(".reveal-wrap")) return;
      const wrap = document.createElement("div");
      wrap.className = "reveal-wrap";
      input.insertAdjacentElement("beforebegin", wrap);
      wrap.appendChild(input);
      const button = document.createElement("button");
      button.type = "button";
      button.className = "reveal";
      button.setAttribute("aria-controls", input.id);
      function show(on) {
        input.type = on ? "text" : "password";
        button.innerHTML = on ? EYE_OFF : EYE;
        button.setAttribute("aria-pressed", on ? "true" : "false");
        button.setAttribute("aria-label", on ? "Hide password" : "Show password");
        button.title = on ? "Hide password" : "Show password";
      }
      show(false);
      button.addEventListener("click", function () {
        show(input.type === "password");
        input.focus();
      });
      if (input.form) input.form.addEventListener("submit", function () { show(false); });
      wrap.appendChild(button);
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    addRevealButtons(document);
    const toggle = document.querySelector(".theme-toggle");
    if (toggle) {
      const label = function () {
        const dark = document.documentElement.getAttribute("data-theme") === "dark";
        toggle.textContent = dark ? "☀" : "☾";
        toggle.setAttribute("aria-label", dark ? "Switch to light mode" : "Switch to dark mode");
      };
      label();
      toggle.addEventListener("click", function () {
        const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
        document.documentElement.setAttribute("data-theme", next);
        try { localStorage.setItem("peerhours-theme", next); } catch (e) { /* ignore */ }
        label();
      });
    }
    const logout = document.querySelector("[data-logout]");
    if (logout) {
      logout.addEventListener("click", async function () {
        await api("/auth/logout", { method: "POST" }).catch(function () {});
        window.location.href = "/";
      });
    }
    // Accounts that are both tutee and tutor: switch which one you're using.
    document.querySelectorAll("[data-switch-role]").forEach(function (button) {
      button.addEventListener("click", async function () {
        if (button.getAttribute("aria-pressed") === "true") return;
        button.disabled = true;
        try {
          const data = await api("/auth/me/role", { method: "PUT", body: { role: button.dataset.switchRole } });
          window.location.href = data.redirect;
        } catch (error) {
          button.disabled = false;
          toast(error.message, "error");
        }
      });
    });
    // "Also tutor" / "Also get help": add the other role, then open its dashboard.
    document.querySelectorAll("[data-add-role]").forEach(function (button) {
      button.addEventListener("click", async function () {
        const role = button.dataset.addRole;
        button.disabled = true;
        try {
          await api("/auth/me/roles", { method: "POST", body: { role: role } });
          const data = await api("/auth/me/role", { method: "PUT", body: { role: role } });
          window.location.href = data.redirect + "?welcome=1";
        } catch (error) {
          button.disabled = false;
          toast(error.message, "error");
        }
      });
    });
    initCounters();
  });

  window.PH = { api, toast, confirmDialog, showErrors, clearErrors, busy, el, dateParts, formToObject, initTabs, timeSelect, setTime, actionError, clock, label };
})();
