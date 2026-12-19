// Shows a tutoring request as a log entry with the buttons the viewer may use.
// Shared by the tutee, tutor and coordinator dashboards.
(function () {
  "use strict";

  // What each status button says and asks before acting.
  const ACTIONS = {
    scheduled: { label: "Accept", confirm: null },
    declined: { label: "Decline", ask: "Reason (the tutee sees this)", minText: 3, title: "Decline this request?" },
    cancelled: { label: "Cancel session", danger: true, title: "Cancel this session?", body: "The other person gets a notice. This can't be undone." },
    no_show: { label: "Mark no-show", title: "Mark as no-show?", body: "Use this when the tutee didn't come. No hours are logged." },
    confirmed: { label: "Confirm hours", title: "Confirm these hours?", body: "They will count toward the tutor's service hours." },
    disputed: { label: "Dispute", ask: "What's wrong with the logged time?", minText: 3, title: "Dispute the logged hours?", danger: true },
    voided: { label: "Void hours", ask: "Reason for voiding", minText: 3, title: "Void these hours?", danger: true },
  };

  function entry(req, viewer, handlers) {
    const p = PH.dateParts(req.session_date);
    const who = viewer === "tutee" ? "with " + req.tutor_name : viewer === "tutor" ? "for " + req.tutee_name : req.tutee_name + " → " + req.tutor_name;
    const buttons = [];

    if (req.can_pay && handlers.onPay) {
      const pay = PH.el("button", { type: "button", className: "btn small", text: "Pay " + req.price_label });
      pay.addEventListener("click", function () { handlers.onPay(req, pay); });
      buttons.push(pay);
      if (req.pending_payment_id && handlers.onCheckPayment) {
        // Back from the checkout tab without being redirected? This asks the payment provider.
        const check = PH.el("button", { type: "button", className: "btn small secondary", text: "Check payment" });
        check.addEventListener("click", function () { handlers.onCheckPayment(req.pending_payment_id, check); });
        buttons.push(check);
      }
    }
    if (req.can_log && handlers.onLog) {
      buttons.push(PH.el("button", { type: "button", className: "btn small", text: "Log hours", onclick: function () { handlers.onLog(req); } }));
    }
    req.actions.forEach(function (status) {
      const spec = ACTIONS[status];
      if (!spec) return;
      const cls = "btn small" + (spec.danger ? " secondary" : status === "scheduled" || status === "confirmed" ? "" : " secondary");
      const button = PH.el("button", { type: "button", className: cls, text: spec.label });
      button.addEventListener("click", function () { act(req, status, button, handlers.reload); });
      buttons.push(button);
    });
    if (req.can_edit && handlers.onEdit) {
      buttons.push(PH.el("button", { type: "button", className: "btn small secondary", text: "Edit", onclick: function () { handlers.onEdit(req); } }));
      const del = PH.el("button", { type: "button", className: "btn small secondary", text: "Delete" });
      del.addEventListener("click", async function () {
        const ok = await PH.confirmDialog({ title: "Delete this request?", body: "The tutor hasn't answered yet, so it will be removed completely.", confirmLabel: "Delete", danger: true });
        if (!ok) return;
        PH.busy(del, async function () {
          try {
            await PH.api("/requests/" + req.id, { method: "DELETE" });
            PH.toast("Request deleted.");
            handlers.reload();
          } catch (error) { PH.actionError(del, error.message); }
        });
      });
      buttons.push(del);
    }

    const details = [
      PH.el("h3", {}, [document.createTextNode(req.subject_code + " · " + req.subject_title + " ")]),
      PH.el("div", { className: "meta" }, [
        PH.el("span", { className: "badge " + req.status, text: req.status_label }),
        req.payment ? document.createTextNode(" ") : null,
        req.payment ? PH.el("span", { className: "badge pay-" + req.payment, text: req.payment_label }) : null,
        document.createTextNode("  " + req.time_label + " · " + req.duration_label + " · " + req.price_label + " · " + who),
      ]),
      PH.el("p", { className: "note", text: "“" + req.topic + "”" }),
    ];
    if (req.logged_label) {
      details.push(PH.el("p", { className: "meta mono", text: "Logged: " + req.logged_label + (req.log_notes ? " — " + req.log_notes : "") }));
    }
    if (req.status_note) details.push(PH.el("p", { className: "meta", text: "Note: " + req.status_note }));
    if (buttons.length) details.push(PH.el("div", { className: "actions" }, buttons));

    return PH.el("li", { className: "entry", "data-request": req.id }, [
      PH.el("div", { className: "date" }, [PH.el("strong", { text: p.month + " " + p.day }), document.createTextNode(p.weekday)]),
      PH.el("div", {}, details),
    ]);
  }

  async function act(req, status, button, reload) {
    const spec = ACTIONS[status];
    let note = "";
    if (spec.ask) {
      const text = await PH.confirmDialog({ title: spec.title, body: spec.body, askText: spec.ask, minText: spec.minText, confirmLabel: spec.label, danger: spec.danger });
      if (text === false) return;
      note = text;
    } else if (spec.title) {
      const ok = await PH.confirmDialog({ title: spec.title, body: spec.body, confirmLabel: spec.label, danger: spec.danger });
      if (!ok) return;
    }
    await PH.busy(button, async function () {
      try {
        const data = await PH.api("/requests/" + req.id + "/status", { method: "PUT", body: { status: status, note: note } });
        PH.toast(data.request.status_label + ".");
        reload();
      } catch (error) {
        // e.g. "You already have another session that overlaps this one." under the button pressed
        PH.actionError(button, error.message);
      }
    });
  }

  function renderList(container, requests, viewer, handlers, emptyText) {
    container.innerHTML = "";
    if (!requests.length) {
      container.append(PH.el("p", { className: "empty", text: emptyText }));
      return;
    }
    const list = PH.el("ul", { className: "list" });
    requests.forEach(function (req) { list.append(entry(req, viewer, handlers)); });
    container.append(list);
  }

  function showLoadError(container, error) {
    container.innerHTML = "";
    container.append(PH.el("p", { className: "notice warn", text: "Couldn't load this: " + error.message }));
  }

  window.PHRequests = { renderList, showLoadError };
})();
