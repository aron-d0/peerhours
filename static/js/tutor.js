// Tutor dashboard: answer requests, log hours, see hours, edit subjects and free times.
document.addEventListener("DOMContentLoaded", function () {
  "use strict";
  PH.initTabs(document.querySelector(".tabs"));
  const panels = {
    requests: document.getElementById("panel-requests"),
    schedule: document.getElementById("panel-schedule"),
    log: document.getElementById("panel-log"),
  };
  const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

  if (new URLSearchParams(location.search).get("welcome")) {
    PH.toast("Welcome! Add your subjects and free times so tutees can find you.");
    document.getElementById("tab-profile").click();
    history.replaceState(null, "", location.pathname);
  }

  // ---- Hours summary --------------------------------------------------------
  async function loadHours() {
    const box = document.querySelector("[data-hours]");
    try {
      const data = await PH.api("/hours");
      const s = data.summary;
      box.innerHTML = "";
      const ruler = PH.el("div", { className: "ruler", role: "img", "aria-label": s.progress_percent + "% of the way to " + (s.next_tier || "the top tier") }, [PH.el("span")]);
      ruler.firstChild.style.width = s.progress_percent + "%";
      box.append(
        PH.el("div", { className: "stat-row" }, [
          PH.el("div", { className: "stat" }, [PH.el("strong", { text: s.display }), PH.el("span", { text: "confirmed hours" })]),
          PH.el("div", { className: "stat" }, [PH.el("strong", { text: String(s.sessions) }), PH.el("span", { text: "sessions counted" })]),
          PH.el("div", { className: "stat" }, [PH.el("strong", { text: s.pending_minutes ? Math.floor(s.pending_minutes / 60) + " h " + String(s.pending_minutes % 60).padStart(2, "0") + " min" : "0 h" }), PH.el("span", { text: "waiting for tutee OK" })]),
          PH.el("div", { className: "stat" }, [s.tier ? PH.el("span", { className: "badge tier-" + s.tier.toLowerCase(), text: s.tier + " certificate" }) : PH.el("strong", { text: "—" }), PH.el("span", { text: s.tier ? " reached" : "no certificate yet" })]),
        ]),
        ruler,
        PH.el("p", { className: "small muted", text: s.next_tier ? Math.ceil(s.minutes_to_next_tier / 60) + " more hour(s) to the " + s.next_tier + " certificate (" + s.progress_percent + "%)." : "You've reached the Gold certificate. Thank you!" })
      );
      renderLog(data.logs);
    } catch (error) {
      PHRequests.showLoadError(box, error);
    }
  }

  function renderLog(logs) {
    panels.log.innerHTML = "";
    if (!logs.length) {
      panels.log.append(PH.el("p", { className: "empty", text: "No hours logged yet." }));
      return;
    }
    const rows = logs.map(function (l) {
      return PH.el("tr", {}, [
        PH.el("td", { className: "mono", text: l.session_date }),
        PH.el("td", { text: l.subject_code || "—" }),
        PH.el("td", { text: l.tutee_name || "—" }),
        PH.el("td", { className: "num mono", text: Math.floor(l.minutes / 60) + ":" + String(l.minutes % 60).padStart(2, "0") }),
        PH.el("td", {}, [PH.el("span", { className: "badge " + (l.counted ? "confirmed" : "logged"), text: l.counted ? "counted" : "waiting" })]),
        PH.el("td", { className: "small", text: l.source === "paper" ? "paper logbook" : "PeerHours" }),
      ]);
    });
    panels.log.append(PH.el("div", { className: "table-wrap" }, [PH.el("table", {}, [
      PH.el("caption", { className: "sr-only", text: "Your most recent hour logs" }),
      PH.el("thead", {}, [PH.el("tr", {}, ["Date", "Subject", "Tutee", "Time", "Status", "Source"].map(function (h, i) { return PH.el("th", { className: i === 3 ? "num" : "", text: h }); }))]),
      PH.el("tbody", {}, rows),
    ])]));
  }

  // ---- Requests and schedule -------------------------------------------------
  const logDialog = document.getElementById("log-dialog");
  const logForm = document.getElementById("log-form");
  let logging = null;
  logDialog.querySelector("[data-close]").addEventListener("click", function () { logDialog.close(); });
  function openLog(req) {
    logging = req;
    PH.clearErrors(logForm);
    logForm.reset();
    logForm.elements.minutes.value = req.duration_minutes;
    logForm.elements.minutes.max = req.duration_minutes + 60;
    logDialog.querySelector("[data-log-summary]").textContent = req.subject_code + " with " + req.tutee_name + ", " + req.session_date + " " + req.time_label + " (planned " + req.duration_label + ").";
    logDialog.showModal();
  }
  logForm.addEventListener("submit", function (event) {
    event.preventDefault();
    PH.busy(logForm.querySelector("[type=submit]"), async function () {
      PH.clearErrors(logForm);
      const body = PH.formToObject(logForm);
      body.minutes = body.minutes === "" ? "" : Number(body.minutes);
      try {
        await PH.api("/requests/" + logging.id + "/log", { method: "POST", body: body });
        logDialog.close();
        PH.toast("Hours logged. The tutee has been asked to confirm.");
        load();
      } catch (error) { PH.showErrors(logForm, error); }
    });
  });

  async function load() {
    try {
      const data = await PH.api("/requests");
      const all = data.requests;
      const pending = all.filter(function (r) { return r.status === "pending"; }).reverse();
      const schedule = all.filter(function (r) { return r.status === "scheduled" || r.status === "logged" || r.status === "disputed"; }).reverse();
      const handlers = { reload: load, onLog: openLog };
      PHRequests.renderList(panels.requests, pending, "tutor", handlers, "No requests waiting for you.");
      PHRequests.renderList(panels.schedule, schedule, "tutor", handlers, "Nothing scheduled.");
      document.querySelector("[data-count-pending]").textContent = pending.length ? "(" + pending.length + ")" : "";
      loadHours();
    } catch (error) {
      PHRequests.showLoadError(panels.requests, error);
    }
  }
  load();

  // ---- Profile -----------------------------------------------------------------
  const profileForm = document.getElementById("profile-form");
  const windowsBox = profileForm.querySelector("[data-windows]");

  function windowRow(w) {
    const day = PH.el("select", { "aria-label": "Day" }, DAYS.map(function (d, i) { return PH.el("option", { value: String(i), text: d }); }));
    day.value = String(w ? w.weekday : 0);
    const start = PH.el("input", { type: "time", "aria-label": "From", step: 900, value: w ? w.start : "13:00" });
    const end = PH.el("input", { type: "time", "aria-label": "Until", step: 900, value: w ? w.end : "15:00" });
    const remove = PH.el("button", { type: "button", className: "btn small secondary", text: "Remove", "aria-label": "Remove this time block" });
    const row = PH.el("div", { className: "field-row", "data-window": "" }, [day, start, end, remove]);
    remove.addEventListener("click", function () { row.remove(); });
    return row;
  }

  async function loadProfile() {
    try {
      const me = await PH.api("/auth/me");
      const [tutorData, subjectData] = await Promise.all([PH.api("/tutors/" + me.user.id), PH.api("/subjects")]);
      const tutor = tutorData.tutor;
      profileForm.elements.bio.value = tutor.bio || "";
      profileForm.elements.bio.dispatchEvent(new Event("input"));
      const mine = new Set(tutor.subjects.map(function (s) { return s.id; }));
      const list = profileForm.querySelector("[data-subjects]");
      list.innerHTML = "";
      subjectData.subjects.forEach(function (s) {
        list.append(PH.el("label", {}, [PH.el("input", { type: "checkbox", name: "subject_ids", value: String(s.id), checked: mine.has(s.id) }), PH.el("span", { text: s.code + " · " + s.title })]));
      });
      windowsBox.innerHTML = "";
      tutor.availability.forEach(function (w) { windowsBox.append(windowRow(w)); });
    } catch (error) {
      PH.toast("Couldn't load your profile: " + error.message, "error");
    }
  }
  profileForm.querySelector("[data-add-window]").addEventListener("click", function () { windowsBox.append(windowRow(null)); });
  profileForm.addEventListener("submit", function (event) {
    event.preventDefault();
    PH.busy(profileForm.querySelector("[type=submit]"), async function () {
      PH.clearErrors(profileForm);
      const body = {
        bio: profileForm.elements.bio.value.trim(),
        subject_ids: Array.from(profileForm.querySelectorAll("input[name=subject_ids]:checked")).map(function (i) { return Number(i.value); }),
        availability: Array.from(windowsBox.querySelectorAll("[data-window]")).map(function (row) {
          const [day, start, end] = row.querySelectorAll("select, input");
          return { weekday: Number(day.value), start: start.value, end: end.value };
        }),
      };
      try {
        await PH.api("/tutors/me", { method: "PUT", body: body });
        PH.toast("Profile saved. Tutees can now find you for these subjects and times.");
      } catch (error) { PH.showErrors(profileForm, error); }
    });
  });
  loadProfile();
});
