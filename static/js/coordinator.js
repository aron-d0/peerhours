// Coordinator dashboard: hours, certificates, disputes, requests, payments, subjects, users, outbox.
document.addEventListener("DOMContentLoaded", function () {
  "use strict";
  PH.initTabs(document.querySelector(".tabs"));
  const $ = function (sel) { return document.querySelector(sel); };

  function table(headers, rows, caption) {
    return PH.el("div", { className: "table-wrap" }, [PH.el("table", {}, [
      PH.el("caption", { className: "sr-only", text: caption }),
      PH.el("thead", {}, [PH.el("tr", {}, headers.map(function (h) { return PH.el("th", { className: h.num ? "num" : "", text: h.label || h }); }))]),
      PH.el("tbody", {}, rows),
    ])]);
  }
  function fail(box, error) { PHRequests.showLoadError(box, error); }

  // ---- Hours -------------------------------------------------------------------
  async function loadHours() {
    const box = $("#panel-hours");
    try {
      const data = await PH.api("/hours");
      const total = data.tutors.reduce(function (sum, t) { return sum + t.minutes; }, 0);
      box.innerHTML = "";
      box.append(PH.el("div", { className: "stat-row" }, [
        PH.el("div", { className: "stat" }, [PH.el("strong", { text: Math.floor(total / 60) + " h" }), PH.el("span", { text: "confirmed, all tutors" })]),
        PH.el("div", { className: "stat" }, [PH.el("strong", { text: String(data.tutors.length) }), PH.el("span", { text: "active tutors" })]),
        PH.el("div", { className: "stat" }, [PH.el("strong", { text: String(data.tutors.filter(function (t) { return t.minutes; }).length) }), PH.el("span", { text: "with confirmed hours" })]),
      ]));
      box.append(table(["Tutor", { label: "Confirmed", num: true }, { label: "Sessions", num: true }, { label: "Waiting", num: true }], data.tutors.map(function (t) {
        return PH.el("tr", {}, [
          PH.el("td", { text: t.full_name }),
          PH.el("td", { className: "num mono", text: t.display }),
          PH.el("td", { className: "num mono", text: String(t.sessions) }),
          PH.el("td", { className: "num mono", text: t.pending_minutes ? Math.floor(t.pending_minutes / 60) + " h " + String(t.pending_minutes % 60).padStart(2, "0") + " min" : "—" }),
        ]);
      }), "Service hours per tutor"));
    } catch (error) { fail(box, error); }
  }

  // ---- Certificates --------------------------------------------------------------
  async function loadCerts() {
    const box = $("#panel-certs");
    box.innerHTML = "";
    box.append(PH.el("p", { className: "loading", text: "Loading…" }));
    try {
      const data = await PH.api("/certificates");
      box.innerHTML = "";
      box.append(PH.el("p", { className: "muted", text: "Every tutor with confirmed service hours. Each certificate states the hours; open one to print it." }));
      if (!data.tutors.length) { box.append(PH.el("p", { className: "empty", text: "No confirmed hours yet." })); return; }
      box.append(table(["Tutor", { label: "Confirmed hours", num: true }, { label: "Sessions", num: true }, "Certificate"], data.tutors.map(function (t) {
        return PH.el("tr", {}, [PH.el("td", { text: t.full_name }), PH.el("td", { className: "num mono", text: t.display }), PH.el("td", { className: "num mono", text: String(t.sessions) }), PH.el("td", {}, [PH.el("a", { href: "/certificate/" + t.tutor_id, text: "Open / print" })])]);
      }), "Certificate list"));
    } catch (error) { fail(box, error); }
  }

  // ---- Disputes and all requests ---------------------------------------------------
  async function loadDisputes() {
    const box = $("#panel-disputes");
    try {
      const data = await PH.api("/requests?status=disputed");
      PHRequests.renderList(box, data.requests, "coordinator", { reload: reloadWork }, "No disputed hours right now.");
      $("[data-count-disputes]").textContent = data.requests.length ? "(" + data.requests.length + ")" : "";
    } catch (error) { fail(box, error); }
  }
  async function loadAll() {
    const box = $("[data-all-requests]");
    const status = $("#status-filter").value;
    box.innerHTML = "";
    box.append(PH.el("p", { className: "loading", text: "Loading…" }));
    try {
      const data = await PH.api("/requests" + (status ? "?status=" + encodeURIComponent(status) : ""));
      PHRequests.renderList(box, data.requests, "coordinator", { reload: reloadWork }, "No requests with this status.");
    } catch (error) { fail(box, error); }
  }
  function reloadWork() { loadDisputes(); loadAll(); loadHours(); loadPayments(); }
  $("#status-filter").addEventListener("change", loadAll);

  // ---- Subjects ------------------------------------------------------------------
  const subjectForm = $("#subject-form");
  let editingSubject = null;
  async function loadSubjects() {
    const box = $("[data-subject-table]");
    try {
      const data = await PH.api("/subjects");
      const select = subjectForm.elements.prerequisite_id;
      const keep = select.value;
      select.innerHTML = "";
      select.append(PH.el("option", { value: "", text: "None" }));
      data.subjects.forEach(function (s) { select.append(PH.el("option", { value: String(s.id), text: s.code + " · " + s.title })); });
      select.value = keep;
      box.innerHTML = "";
      box.append(table(["Code", "Title", "Requires (nearest first)", { label: "Tutors", num: true }, ""], data.subjects.map(function (s) {
        const edit = PH.el("button", { type: "button", className: "btn small secondary", text: "Edit" });
        edit.addEventListener("click", function () { startEdit(s); });
        const del = PH.el("button", { type: "button", className: "btn small secondary", text: "Delete" });
        del.addEventListener("click", function () { removeSubject(s, del); });
        return PH.el("tr", {}, [
          PH.el("td", { className: "mono", text: s.code }), PH.el("td", { text: s.title }),
          PH.el("td", { className: "mono small", text: s.chain.length ? s.chain.join(" ← ") : "—" }),
          PH.el("td", { className: "num mono", text: String(s.tutor_count) }),
          PH.el("td", {}, [PH.el("div", { className: "actions" }, [edit, del])]),
        ]);
      }), "Subjects"));
    } catch (error) { fail(box, error); }
  }
  function startEdit(s) {
    editingSubject = s;
    PH.clearErrors(subjectForm);
    subjectForm.elements.code.value = s.code;
    subjectForm.elements.title.value = s.title;
    subjectForm.elements.prerequisite_id.value = s.prerequisite_id ? String(s.prerequisite_id) : "";
    $("[data-subject-form-title]").textContent = "Edit " + s.code;
    $("[data-cancel-edit]").hidden = false;
    subjectForm.elements.code.focus();
  }
  function stopEdit() {
    editingSubject = null;
    subjectForm.reset();
    $("[data-subject-form-title]").textContent = "Add a subject";
    $("[data-cancel-edit]").hidden = true;
  }
  $("[data-cancel-edit]").addEventListener("click", stopEdit);
  subjectForm.addEventListener("submit", function (event) {
    event.preventDefault();
    PH.busy(subjectForm.querySelector("[type=submit]"), async function () {
      PH.clearErrors(subjectForm);
      const body = PH.formToObject(subjectForm);
      body.prerequisite_id = body.prerequisite_id ? Number(body.prerequisite_id) : null;
      try {
        if (editingSubject) {
          await PH.api("/subjects/" + editingSubject.id, { method: "PUT", body: body });
          PH.toast(body.code.toUpperCase() + " updated.");
        } else {
          await PH.api("/subjects", { method: "POST", body: body });
          PH.toast(body.code.toUpperCase() + " added.");
        }
        stopEdit();
        loadSubjects();
      } catch (error) { PH.showErrors(subjectForm, error); }
    });
  });
  async function removeSubject(s, button) {
    const ok = await PH.confirmDialog({ title: "Delete " + s.code + "?", body: "Tutors lose it from their list. Subjects used by any session can't be deleted.", confirmLabel: "Delete", danger: true });
    if (!ok) return;
    PH.busy(button, async function () {
      try {
        await PH.api("/subjects/" + s.id, { method: "DELETE" });
        PH.toast(s.code + " deleted.");
        loadSubjects();
      } catch (error) { PH.actionError(button, error.message); }
    });
  }

  // ---- Users -----------------------------------------------------------------------
  let searchTimer = null;
  async function loadUsers() {
    const box = $("[data-users]");
    const params = new URLSearchParams();
    if ($("#role-filter").value) params.set("role", $("#role-filter").value);
    if ($("#user-search").value.trim()) params.set("q", $("#user-search").value.trim());
    try {
      const data = await PH.api("/users?" + params.toString());
      $("[data-role-counts]").textContent = "Accounts: " + Object.entries(data.counts).map(function ([r, n]) { return n + " " + r + "s"; }).join(", ") + ".";
      box.innerHTML = "";
      box.append(table(["Name", "E-mail", "Role", "Program / office", "Status", ""], data.users.map(function (u) {
        const toggle = PH.el("button", { type: "button", className: "btn small secondary", text: u.is_active ? "Deactivate" : "Reactivate" });
        toggle.addEventListener("click", function () { toggleUser(u, toggle); });
        if (u.id === myId) toggle.disabled = true;  // you can't deactivate yourself
        const edit = PH.el("button", { type: "button", className: "btn small", text: "Edit" });
        edit.addEventListener("click", function () { openUserEdit(u); });
        return PH.el("tr", {}, [
          PH.el("td", { text: u.full_name }), PH.el("td", { className: "mono small", text: u.email }), PH.el("td", { text: u.roles.join(" + ") }),
          PH.el("td", { className: "small", text: u.program + (u.year_level ? ", year " + u.year_level : "") }),
          PH.el("td", {}, [PH.el("span", { className: "badge " + (u.is_active ? "confirmed" : "cancelled"), text: u.is_active ? "active" : "inactive" })]),
          PH.el("td", {}, [PH.el("div", { className: "actions" }, [edit, toggle])]),
        ]);
      }), "User accounts"));
    } catch (error) { fail(box, error); }
  }
  // Edit an account: details and (optional) a new password, typed twice.
  const myId = Number(document.getElementById("panel-users").dataset.me);
  const userDialog = document.getElementById("user-dialog");
  const userForm = document.getElementById("user-form");
  let editingUser = null;
  userDialog.querySelector("[data-close]").addEventListener("click", function () { userDialog.close(); });
  function openUserEdit(u) {
    editingUser = u;
    PH.clearErrors(userForm);
    userForm.reset();
    document.getElementById("user-dialog-title").textContent = "Edit " + u.full_name + (u.id === myId ? " (you)" : "");
    userForm.elements.full_name.value = u.full_name;
    userForm.elements.email.value = u.email;
    userForm.elements.program.value = u.program || "";
    userForm.elements.year_level.value = u.year_level ? String(u.year_level) : "";
    userDialog.showModal();
  }
  userForm.addEventListener("submit", function (event) {
    event.preventDefault();
    PH.busy(userForm.querySelector("[type=submit]"), async function () {
      PH.clearErrors(userForm);
      const body = PH.formToObject(userForm);
      body.year_level = body.year_level ? Number(body.year_level) : null;
      body.is_active = editingUser.is_active;
      try {
        const data = await PH.api("/users/" + editingUser.id, { method: "PUT", body: body });
        userDialog.close();
        PH.toast(body.password ? "Saved. " + data.user.full_name + "'s password was changed." : "Account saved.");
        loadUsers();
      } catch (error) { PH.showErrors(userForm, error); }
    });
  });

  async function toggleUser(u, button) {
    const ok = await PH.confirmDialog({
      title: (u.is_active ? "Deactivate " : "Reactivate ") + u.full_name + "?",
      body: u.is_active ? "They are logged out at once and can't log in until reactivated. Their records stay." : "They will be able to log in again.",
      confirmLabel: u.is_active ? "Deactivate" : "Reactivate", danger: u.is_active,
    });
    if (!ok) return;
    PH.busy(button, async function () {
      try {
        await PH.api("/users/" + u.id, { method: "PUT", body: { full_name: u.full_name, program: u.program, year_level: u.year_level, is_active: !u.is_active } });
        PH.toast(u.full_name + (u.is_active ? " deactivated." : " reactivated."));
        loadUsers();
      } catch (error) { PH.actionError(button, error.message); }
    });
  }
  $("#role-filter").addEventListener("change", loadUsers);
  $("#user-search").addEventListener("input", function () { clearTimeout(searchTimer); searchTimer = setTimeout(loadUsers, 250); });

  // ---- Outbox ------------------------------------------------------------------------
  async function loadOutbox() {
    const box = $("[data-outbox]");
    try {
      const data = await PH.api("/outbox");
      box.innerHTML = "";
      if (!data.messages.length) { box.append(PH.el("p", { className: "empty", text: "No notices yet. They appear when tutees request, tutors answer, or hours are logged." })); return; }
      box.append(table(["When", "To", "Subject", "Message"], data.messages.map(function (m) {
        return PH.el("tr", {}, [PH.el("td", { className: "mono small", text: m.created_at }), PH.el("td", { className: "mono small", text: m.to_email }), PH.el("td", { text: m.subject }), PH.el("td", { className: "small", text: m.body })]);
      }), "Simulated e-mail outbox"));
    } catch (error) { fail(box, error); }
  }

  // ---- Payments ----------------------------------------------------------------------
  const PAY_LABELS = { paid: "Paid", refund_due: "Refund due", refunded: "Refunded" };
  async function loadPayments() {
    const box = $("[data-payments]");
    try {
      const [data, rate] = await Promise.all([PH.api("/payments"), PH.api("/rate")]);
      $("#rate-form").elements.hourly_rate.value = String(rate.hourly_rate);
      $("[data-count-refunds]").textContent = data.refunds.length ? "(" + data.refunds.length + ")" : "";
      box.innerHTML = "";
      box.append(PH.el("p", { className: "notice", text: data.mode === "xendit"
        ? "Payments run through Xendit in test mode: real checkout pages, no real money."
        : "No Xendit key is set on this server, so tutees use the simulated checkout. No money moves." }));
      box.append(PH.el("div", { className: "stat-row" }, [
        PH.el("div", { className: "stat" }, [PH.el("strong", { text: data.collected_label }), PH.el("span", { text: "collected this month" })]),
        PH.el("div", { className: "stat" }, [PH.el("strong", { text: String(data.sessions) }), PH.el("span", { text: "sessions paid this month" })]),
        PH.el("div", { className: "stat" }, [PH.el("strong", { text: data.refund_due_label }), PH.el("span", { text: "to refund (" + data.refunds.length + ")" })]),
      ]));
      box.append(PH.el("h2", { text: "Refunds to send" }));
      if (!data.refunds.length) {
        box.append(PH.el("p", { className: "empty", text: "Nothing to refund. A paid session that gets cancelled shows up here." }));
      } else {
        box.append(table(["Tutee", "Session", { label: "Amount", num: true }, "Paid", ""], data.refunds.map(function (p) {
          const done = PH.el("button", { type: "button", className: "btn small", text: "Mark refunded" });
          done.addEventListener("click", function () { markRefunded(p, done); });
          return PH.el("tr", {}, [
            PH.el("td", { text: p.tutee_name }),
            PH.el("td", { text: p.subject_code + " with " + p.tutor_name + ", " + p.session_date }),
            PH.el("td", { className: "num mono", text: p.amount_label }),
            PH.el("td", { className: "mono small", text: p.paid_at }),
            PH.el("td", {}, [done]),
          ]);
        }), "Refunds to send"));
      }
      box.append(PH.el("h2", { text: "Recent payments (latest 25)" }));
      if (!data.recent.length) { box.append(PH.el("p", { className: "empty", text: "No payments yet." })); return; }
      box.append(table(["Paid", "Tutee", "Session", { label: "Amount", num: true }, "Status", "Reference"], data.recent.map(function (p) {
        return PH.el("tr", {}, [
          PH.el("td", { className: "mono small", text: p.paid_at }),
          PH.el("td", { text: p.tutee_name }),
          PH.el("td", { text: p.subject_code + " with " + p.tutor_name + ", " + p.session_date }),
          PH.el("td", { className: "num mono", text: p.amount_label }),
          PH.el("td", {}, [PH.el("span", { className: "badge pay-" + p.status, text: PAY_LABELS[p.status] || p.status })]),
          PH.el("td", { className: "mono small", text: p.reference_no + (p.provider === "simulated" ? " (simulated)" : "") }),
        ]);
      }), "Recent payments"));
    } catch (error) { fail(box, error); }
  }
  async function markRefunded(p, button) {
    const ok = await PH.confirmDialog({ title: "Mark this refund as sent?", body: p.amount_label + " back to " + p.tutee_name + ". They get a notice.", confirmLabel: "Mark refunded" });
    if (!ok) return;
    PH.busy(button, async function () {
      try {
        await PH.api("/payments/" + p.id + "/refunded", { method: "PUT" });
        PH.toast("Refund marked as sent.");
        loadPayments();
      } catch (error) { PH.actionError(button, error.message); }
    });
  }
  const rateForm = $("#rate-form");
  rateForm.addEventListener("submit", function (event) {
    event.preventDefault();
    PH.busy(rateForm.querySelector("[type=submit]"), async function () {
      PH.clearErrors(rateForm);
      try {
        const data = await PH.api("/rate", { method: "PUT", body: { hourly_rate: Number(rateForm.elements.hourly_rate.value) } });
        PH.toast("Rate saved: " + data.label + ".");
      } catch (error) { PH.showErrors(rateForm, error); }
    });
  });

  // Load what's visible now; the rest when its tab opens.
  const loaders = { "tab-payments": loadPayments, "tab-certs": loadCerts, "tab-requests": loadAll, "tab-subjects": loadSubjects, "tab-users": loadUsers, "tab-outbox": loadOutbox, "tab-disputes": loadDisputes, "tab-hours": loadHours };
  document.querySelector(".tabs").addEventListener("tab:shown", function (event) {
    const load = loaders[event.target.id];
    if (load) load();
  });
  loadHours();
  loadDisputes();
  loadPayments(); // also fills the refund count on the tab
});
