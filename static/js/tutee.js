// Tutee dashboard: search for tutors, request one, manage own sessions.
document.addEventListener("DOMContentLoaded", function () {
  "use strict";
  const searchForm = document.getElementById("search-form");
  const matchesBox = document.getElementById("matches");
  const panels = {
    upcoming: document.getElementById("panel-upcoming"),
    confirm: document.getElementById("panel-confirm"),
    past: document.getElementById("panel-past"),
  };
  PH.initTabs(document.querySelector(".tabs"));

  if (new URLSearchParams(location.search).get("welcome")) {
    PH.toast("Welcome to PeerHours! Ask for help below.");
    history.replaceState(null, "", location.pathname);
  }

  // Subjects for the picker.
  PH.api("/subjects").then(function (data) {
    const select = searchForm.elements.subject_id;
    select.innerHTML = "";
    select.append(PH.el("option", { value: "", text: "Choose a subject…" }));
    data.subjects.forEach(function (s) {
      select.append(PH.el("option", { value: s.id, text: s.code + " · " + s.title }));
    });
  }).catch(function (error) { PH.toast("Couldn't load subjects: " + error.message, "error"); });

  function searchQuery() {
    const data = PH.formToObject(searchForm);
    return { subject_id: data.subject_id, session_date: data.session_date, start_time: data.start_time, duration_minutes: data.duration_minutes, topic: data.topic };
  }

  searchForm.addEventListener("submit", function (event) {
    event.preventDefault();
    PH.busy(searchForm.querySelector("[type=submit]"), async function () {
      PH.clearErrors(searchForm);
      const q = searchQuery();
      if (q.topic.length < 5) {
        PH.showErrors(searchForm, { message: "Please fix the highlighted fields.", fields: { topic: "Tell the tutor a little about what you need (at least 5 characters)." } });
        return;
      }
      matchesBox.innerHTML = "";
      matchesBox.append(PH.el("p", { className: "loading", text: "Finding tutors…" }));
      try {
        const params = new URLSearchParams({ subject_id: q.subject_id, session_date: q.session_date, start_time: q.start_time, duration_minutes: q.duration_minutes });
        const data = await PH.api("/matches?" + params.toString());
        showMatches(data.matches, q);
      } catch (error) {
        matchesBox.innerHTML = "";
        PH.showErrors(searchForm, error);
      }
    });
  });

  function showMatches(matches, q) {
    matchesBox.innerHTML = "";
    matchesBox.append(PH.el("h3", { text: matches.length ? matches.length + " tutor" + (matches.length > 1 ? "s" : "") + " can take this" : "No tutor is free then" }));
    if (!matches.length) {
      matchesBox.append(PH.el("p", { className: "empty", text: "Nobody who tutors this subject is free at that time. Try another day or time; most tutors are free in the afternoon." }));
      return;
    }
    matches.forEach(function (m) {
      const t = m.tutor;
      const breakdown = PH.el("ul", { className: "breakdown" }, m.breakdown.map(function (b) {
        return PH.el("li", {}, [PH.el("span", { className: "pts", text: b.points + "/" + b.max }), PH.el("span", { text: b.rule + ": " + b.note })]);
      }));
      const button = PH.el("button", { type: "button", className: "btn small", text: "Request " + t.full_name.split(" ")[0] });
      button.addEventListener("click", function () { requestTutor(t, q, button); });
      matchesBox.append(PH.el("article", { className: "card index-card match" }, [
        PH.el("div", {}, [
          PH.el("h3", { text: t.full_name }),
          PH.el("p", { className: "meta small muted", text: t.program + (t.year_level ? ", year " + t.year_level : "") }),
          t.bio ? PH.el("p", { className: "small", text: t.bio }) : null,
          PH.el("div", { className: "chips" }, t.subjects.map(function (s) { return PH.el("span", { className: "chip", text: s.code }); })),
          breakdown,
          PH.el("div", { className: "actions" }, [button]),
        ]),
        PH.el("div", { className: "score", "aria-label": "Match score " + m.score + " of " + m.max_score }, [PH.el("strong", { text: String(m.score) }), PH.el("span", { text: "of " + m.max_score })]),
      ]));
    });
  }

  async function requestTutor(tutor, q, button) {
    await PH.busy(button, async function () {
      try {
        await PH.api("/requests", {
          method: "POST",
          body: { tutor_id: tutor.id, subject_id: Number(q.subject_id), topic: q.topic, session_date: q.session_date, start_time: q.start_time, duration_minutes: Number(q.duration_minutes) },
        });
        PH.toast("Request sent to " + tutor.full_name + ". You'll get a notice when they answer.");
        matchesBox.innerHTML = "";
        searchForm.reset();
        load();
      } catch (error) {
        // Shown on this tutor's card, and under the form field it is about (e.g. Start).
        PH.actionError(button, error.message);
        if (error.fields && Object.keys(error.fields).length) PH.showErrors(searchForm, error);
      }
    });
  }

  // Editing a pending request.
  const editDialog = document.getElementById("edit-dialog");
  const editForm = document.getElementById("edit-form");
  let editing = null;
  editDialog.querySelector("[data-close]").addEventListener("click", function () { editDialog.close(); });
  function openEdit(req) {
    editing = req;
    PH.clearErrors(editForm);
    editForm.elements.topic.value = req.topic;
    editForm.elements.session_date.value = req.session_date;
    PH.setTime(editForm.elements.start_time, req.start_minute);
    editForm.elements.duration_minutes.value = String(req.duration_minutes);
    editDialog.showModal();
  }
  editForm.addEventListener("submit", function (event) {
    event.preventDefault();
    PH.busy(editForm.querySelector("[type=submit]"), async function () {
      PH.clearErrors(editForm);
      const body = PH.formToObject(editForm);
      body.duration_minutes = Number(body.duration_minutes);
      try {
        await PH.api("/requests/" + editing.id, { method: "PUT", body: body });
        editDialog.close();
        PH.toast("Request updated.");
        load();
      } catch (error) { PH.showErrors(editForm, error); }
    });
  });

  async function load() {
    try {
      const data = await PH.api("/requests");
      const all = data.requests;
      const upcoming = all.filter(function (r) { return r.status === "pending" || r.status === "scheduled"; }).reverse();
      const toConfirm = all.filter(function (r) { return r.status === "logged"; });
      const past = all.filter(function (r) { return upcoming.indexOf(r) === -1 && toConfirm.indexOf(r) === -1; });
      const handlers = { reload: load, onEdit: openEdit };
      PHRequests.renderList(panels.upcoming, upcoming, "tutee", handlers, "No upcoming sessions. Ask for help on the left.");
      PHRequests.renderList(panels.confirm, toConfirm, "tutee", handlers, "Nothing to confirm right now.");
      PHRequests.renderList(panels.past, past, "tutee", handlers, "No past sessions yet.");
      document.querySelector("[data-count-confirm]").textContent = toConfirm.length ? "(" + toConfirm.length + ")" : "";
    } catch (error) {
      PHRequests.showLoadError(panels.upcoming, error);
    }
  }
  load();
});
