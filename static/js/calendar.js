// The general calendar: a week view (time grid) and a month view, like a
// desk calendar app. All the rules (holidays, booked times, campus hours)
// are applied on the server in services/calendar.py; this file only draws.
document.addEventListener("DOMContentLoaded", function () {
  "use strict";
  const root = document.getElementById("calendar");
  const grid = root.querySelector("[data-cal-grid]");
  const title = root.querySelector(".cal-title");
  const errorBox = root.querySelector("[data-cal-error]");
  const filters = document.getElementById("cal-filters");
  const subjectSelect = filters.elements.subject_id;
  const tutorSelect = filters.elements.tutor_id;
  const dialog = document.getElementById("slot-dialog");
  const role = root.dataset.role;
  const todayIso = root.dataset.today;
  const SLOT_REM = 1.75; // height of one 30-minute row

  const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  const LONG_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

  // ---- Dates without time zones: "2026-12-14" <-> {y, m, d} -------------
  function parse(iso) { const p = iso.split("-").map(Number); return new Date(Date.UTC(p[0], p[1] - 1, p[2])); }
  function iso(date) { return date.toISOString().slice(0, 10); }
  function addDays(date, n) { const copy = new Date(date); copy.setUTCDate(copy.getUTCDate() + n); return copy; }
  function weekday(date) { return (date.getUTCDay() + 6) % 7; } // 0 = Monday, like the server
  function mondayOf(date) { return addDays(date, -weekday(date)); }
  function longDate(isoDate) { const d = parse(isoDate); return LONG_DAYS[weekday(d)] + ", " + MONTHS[d.getUTCMonth()] + " " + d.getUTCDate(); }

  // ---- State, kept in the address bar so a reload or shared link opens the same view
  const params = new URLSearchParams(location.search);
  const state = {
    view: params.get("view") === "month" ? "month" : "week",
    date: /^\d{4}-\d{2}-\d{2}$/.test(params.get("date") || "") ? params.get("date") : todayIso,
    subject_id: params.get("subject_id") || "",
    tutor_id: params.get("tutor_id") || "",
  };

  function range() {
    const anchor = parse(state.date);
    if (state.view === "week") {
      const start = mondayOf(anchor);
      return { from: start, to: addDays(start, 6) };
    }
    const first = new Date(Date.UTC(anchor.getUTCFullYear(), anchor.getUTCMonth(), 1));
    const start = mondayOf(first);
    return { from: start, to: addDays(start, 41) }; // always 6 rows, like a wall calendar
  }

  function heading() {
    const r = range();
    if (state.view === "month") {
      const anchor = parse(state.date);
      return MONTHS[anchor.getUTCMonth()] + " " + anchor.getUTCFullYear();
    }
    const a = r.from, b = r.to;
    const sameMonth = a.getUTCMonth() === b.getUTCMonth();
    return MONTHS[a.getUTCMonth()] + " " + a.getUTCDate() + " – " + (sameMonth ? "" : MONTHS[b.getUTCMonth()] + " ") + b.getUTCDate() + ", " + b.getUTCFullYear();
  }

  function remember() {
    const next = new URLSearchParams();
    next.set("view", state.view);
    next.set("date", state.date);
    if (state.subject_id) next.set("subject_id", state.subject_id);
    if (state.tutor_id) next.set("tutor_id", state.tutor_id);
    history.replaceState(null, "", location.pathname + "?" + next.toString());
  }

  // ---- Loading ------------------------------------------------------------
  let loadToken = 0;
  async function load() {
    const token = ++loadToken; // a slow reply for an older view must not overwrite a newer one
    remember();
    title.textContent = heading();
    root.querySelectorAll("[data-view]").forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.view === state.view)); });
    errorBox.textContent = "";
    grid.setAttribute("aria-busy", "true");
    const r = range();
    const query = new URLSearchParams({ view: state.view, from: iso(r.from), to: iso(r.to) });
    if (state.subject_id) query.set("subject_id", state.subject_id);
    if (state.tutor_id) query.set("tutor_id", state.tutor_id);
    try {
      const data = await PH.api("/calendar?" + query.toString());
      if (token !== loadToken) return;
      fillTutors(data.tutors);
      root.querySelector("[data-holiday-note]").hidden = data.holiday_source === "api";
      grid.innerHTML = "";
      grid.append(state.view === "week" ? weekView(data) : monthView(data));
    } catch (error) {
      if (token !== loadToken) return;
      errorBox.textContent = error.message;
    } finally {
      if (token === loadToken) grid.removeAttribute("aria-busy");
    }
  }

  function fillTutors(tutors) {
    const chosen = state.tutor_id;
    tutorSelect.innerHTML = "";
    tutorSelect.append(PH.el("option", { value: "", text: state.subject_id ? "All tutors of this subject" : "All tutors" }));
    tutors.forEach(function (t) { tutorSelect.append(PH.el("option", { value: String(t.id), text: t.full_name })); });
    // A tutor who doesn't teach the newly chosen subject drops out of the filter.
    if (chosen && tutors.some(function (t) { return String(t.id) === chosen; })) {
      tutorSelect.value = chosen;
    } else if (chosen) {
      state.tutor_id = "";
      remember();
    }
  }

  // ---- Week view ----------------------------------------------------------
  function weekView(data) {
    const open = data.campus.open, close = data.campus.close, slot = data.campus.slot;
    const rows = (close - open) / slot;
    const wrap = PH.el("div", { className: "cal-week" });

    const head = PH.el("div", { className: "cal-week-head" }, [PH.el("span", { className: "gutter" })]);
    const allDay = PH.el("div", { className: "cal-allday" }, [PH.el("span", { className: "gutter", text: "All day" })]);
    const body = PH.el("div", { className: "cal-week-body" });
    const gutter = PH.el("div", { className: "gutter hours" });
    for (let m = open; m < close; m += 60) {
      const label = PH.el("span", { text: hourLabel(m) });
      label.style.top = ((m - open) / slot) * SLOT_REM + "rem";
      gutter.append(label);
    }
    body.append(gutter);
    body.style.height = rows * SLOT_REM + "rem";

    data.days.forEach(function (day) {
      const d = parse(day.date);
      const isToday = day.date === data.today;
      head.append(PH.el("div", { className: "cal-day-head" + (isToday ? " today" : "") }, [
        PH.el("span", { className: "dow", text: DAYS[day.weekday] }),
        PH.el("span", { className: "num", text: String(d.getUTCDate()) }),
      ]));
      const chips = [];
      if (day.holiday) chips.push(PH.el("span", { className: "cal-chip holiday", text: day.holiday }));
      else if (day.weekday === 6) chips.push(PH.el("span", { className: "cal-chip closed", text: "Closed" }));
      allDay.append(PH.el("div", { className: "cal-allday-cell" }, chips));

      const column = PH.el("div", { className: "cal-col" + (day.closed ? " closed" : "") + (isToday ? " today" : ""), "data-date": day.date });
      if (day.closed && day.closed !== "Past" && !day.holiday && day.weekday !== 6) {
        column.append(PH.el("span", { className: "cal-col-note", text: day.closed }));
      }
      body.append(column);
    });

    // Free slots: one cell per 30 minutes, shaded by how many tutors are free.
    const columns = {};
    body.querySelectorAll(".cal-col").forEach(function (c) { columns[c.dataset.date] = c; });
    let previous = null;
    data.slots.forEach(function (s) {
      const column = columns[s.date];
      if (!column) return;
      const count = s.tutors.length;
      // Shades for 1, 2–3, 4–6 and 7+ tutors: the busy afternoons stand out from quiet mornings.
      const level = count >= 7 ? 4 : count >= 4 ? 3 : count >= 2 ? 2 : 1;
      // Label only where a run starts or the count changes, so a long free stretch reads as one band.
      const continues = previous && previous.date === s.date && previous.start_minute + slot === s.start_minute && previous.tutors.length === count;
      const cell = PH.el("button", {
        type: "button",
        className: "cal-free level-" + level + (continues ? " continues" : ""),
        "aria-label": longDate(s.date) + ", " + s.label + ": " + count + " tutor" + (count === 1 ? "" : "s") + " free",
      }, continues ? [] : [PH.el("span", { text: count === 1 ? s.tutors[0].full_name.split(" ")[0] + " free" : count + " free" })]);
      cell.style.top = ((s.start_minute - open) / slot) * SLOT_REM + "rem";
      cell.style.height = SLOT_REM + "rem";
      cell.addEventListener("click", function () { openSlot(s); });
      column.append(cell);
      previous = s;
    });

    // Sessions on top, side by side where they overlap (a coordinator sees everyone's).
    const byDay = {};
    data.sessions.forEach(function (s) { (byDay[s.date] = byDay[s.date] || []).push(s); });
    Object.keys(byDay).forEach(function (date) {
      const column = columns[date];
      if (!column) return;
      layoutLanes(byDay[date]).forEach(function (placed) {
        const s = placed.item;
        const block = PH.el("button", { type: "button", className: "cal-event " + s.status, "aria-label": s.subject_code + ", " + s.time_label + ", " + s.status_label + ", " + s.with }, [
          PH.el("strong", { text: s.subject_code }),
          PH.el("span", { text: s.time_label }),
          PH.el("span", { className: "who", text: s.with }),
        ]);
        block.style.top = ((Math.max(s.start_minute, open) - open) / slot) * SLOT_REM + "rem";
        block.style.height = Math.max(1, (Math.min(s.end_minute, close) - Math.max(s.start_minute, open)) / slot) * SLOT_REM + "rem";
        block.style.left = (placed.lane / placed.lanes) * 100 + "%";
        block.style.width = "calc(" + 100 / placed.lanes + "% - 3px)";
        block.addEventListener("click", function () { openSession(s); });
        column.append(block);
      });
    });

    // The red "now" line on today's column.
    const todayColumn = columns[data.today];
    const now = new Date();
    const minutes = now.getHours() * 60 + now.getMinutes();
    if (todayColumn && minutes >= open && minutes <= close) {
      const line = PH.el("span", { className: "cal-now", "aria-hidden": "true" });
      line.style.top = ((minutes - open) / slot) * SLOT_REM + "rem";
      todayColumn.append(line);
    }

    // Nothing left to book this week (a Saturday evening, a Sunday, a holiday week): say so above the grid,
    // with a one-click way to the next week, instead of leaving an empty grid to puzzle over.
    if (!data.slots.length) {
      const next = PH.el("button", { type: "button", className: "btn small", text: "See next week" });
      next.addEventListener("click", function () { step(1); });
      const why = state.tutor_id || state.subject_id ? "No free times this week for this filter." : data.today >= data.from && data.today <= data.to ? "No free times left this week." : "No free times this week.";
      wrap.append(PH.el("div", { className: "cal-empty" }, [PH.el("span", { text: why }), next]));
    }
    wrap.append(head, allDay, PH.el("div", { className: "cal-scroll" }, [body]));
    return wrap;
  }

  /** Give overlapping events their own lane, like a calendar app does. */
  function layoutLanes(items) {
    items.sort(function (a, b) { return a.start_minute - b.start_minute || b.end_minute - a.end_minute; });
    const placed = [];
    let cluster = [], clusterEnd = -1, laneEnds = [];
    function flush() {
      cluster.forEach(function (p) { p.lanes = laneEnds.length; });
      cluster = []; laneEnds = [];
    }
    items.forEach(function (item) {
      if (item.start_minute >= clusterEnd) { flush(); clusterEnd = -1; }
      let lane = laneEnds.findIndex(function (end) { return end <= item.start_minute; });
      if (lane === -1) { lane = laneEnds.length; laneEnds.push(item.end_minute); } else { laneEnds[lane] = item.end_minute; }
      const p = { item: item, lane: lane, lanes: 1 };
      cluster.push(p); placed.push(p);
      clusterEnd = Math.max(clusterEnd, item.end_minute);
    });
    flush();
    return placed;
  }

  function hourLabel(minutes) {
    const h = Math.floor(minutes / 60);
    return (h % 12 || 12) + (h < 12 ? " AM" : " PM");
  }

  // ---- Month view ---------------------------------------------------------
  function monthView(data) {
    const anchorMonth = parse(state.date).getUTCMonth();
    const wrap = PH.el("div", { className: "cal-month" });
    wrap.append(PH.el("div", { className: "cal-month-head" }, DAYS.map(function (d) { return PH.el("span", { text: d }); })));
    const cells = PH.el("div", { className: "cal-month-grid" });
    const byDay = {};
    data.sessions.forEach(function (s) { (byDay[s.date] = byDay[s.date] || []).push(s); });

    data.days.forEach(function (day) {
      const d = parse(day.date);
      const outside = d.getUTCMonth() !== anchorMonth;
      const items = [];
      if (day.holiday) items.push(PH.el("span", { className: "cal-chip holiday", text: day.holiday }));
      const sessions = byDay[day.date] || [];
      sessions.slice(0, 3).forEach(function (s) {
        items.push(PH.el("span", { className: "cal-chip session " + s.status, text: s.subject_code + " " + s.time_label.split("–")[0] }));
      });
      if (sessions.length > 3) items.push(PH.el("span", { className: "cal-more", text: "+" + (sessions.length - 3) + " more" }));
      if (!day.closed && day.free_tutors) {
        items.push(PH.el("span", { className: "cal-chip free", text: day.free_tutors + " tutor" + (day.free_tutors === 1 ? "" : "s") + " free" }));
      }
      const label = longDate(day.date) + (day.holiday ? ", " + day.holiday : "") + (day.closed ? ", " + day.closed : ", " + day.free_tutors + " tutors free") + (sessions.length ? ", " + sessions.length + " sessions" : "");
      const cell = PH.el("button", {
        type: "button",
        className: "cal-month-cell" + (outside ? " outside" : "") + (day.closed ? " closed" : "") + (day.date === data.today ? " today" : ""),
        "aria-label": label + ". Open this week.",
      }, [PH.el("span", { className: "num", text: String(d.getUTCDate()) })].concat(items));
      cell.addEventListener("click", function () {
        state.view = "week";
        state.date = day.date;
        load();
      });
      cells.append(cell);
    });
    wrap.append(cells);
    return wrap;
  }

  // ---- Pop-ups -------------------------------------------------------------
  const dialogTitle = dialog.querySelector("h2");
  const dialogBody = dialog.querySelector("[data-slot-body]");
  dialog.querySelector("[data-close]").addEventListener("click", function () { dialog.close(); });
  dialog.addEventListener("click", function (event) { if (event.target === dialog) dialog.close(); });

  function openSlot(s) {
    dialogTitle.textContent = longDate(s.date) + ", " + s.label;
    dialogBody.innerHTML = "";
    dialogBody.append(PH.el("p", { className: "muted", text: s.tutors.length + " tutor" + (s.tutors.length === 1 ? " is" : "s are") + " free from this time." }));
    const list = PH.el("ul", { className: "list slot-tutors" });
    s.tutors.forEach(function (t) {
      const longest = Math.min(180, t.free_until - s.start_minute);
      const row = [PH.el("div", {}, [PH.el("strong", { text: t.full_name }), PH.el("span", { className: "small muted", text: " free until " + t.free_until_label })])];
      if (role === "tutee") {
        const next = new URLSearchParams({ session_date: s.date, start_time: PH.clock(s.start_minute), tutor_id: String(t.id), duration_minutes: String(Math.min(60, longest)) });
        if (state.subject_id) next.set("subject_id", state.subject_id);
        row.push(PH.el("a", { className: "btn small", href: "/tutee?" + next.toString(), text: "Request" }));
      }
      list.append(PH.el("li", { className: "slot-tutor" }, row));
    });
    dialogBody.append(list);
    if (role === "tutee" && !state.subject_id) {
      dialogBody.append(PH.el("p", { className: "small muted", text: "You'll choose the subject on the next page. Pick a subject on the left first to see only tutors who teach it." }));
    }
    dialog.showModal();
  }

  function openSession(s) {
    dialogTitle.textContent = s.subject_code + " · " + longDate(s.date);
    dialogBody.innerHTML = "";
    dialogBody.append(
      PH.el("p", {}, [PH.el("span", { className: "badge " + s.status, text: s.status_label })]),
      PH.el("p", { text: s.time_label + ", " + s.with }),
      PH.el("p", {}, [PH.el("a", { href: role === "coordinator" ? "/coordinator#tab-requests" : "/" + role, text: "Open it on your dashboard" })])
    );
    dialog.showModal();
  }

  // ---- Controls ------------------------------------------------------------
  root.querySelector('[data-cal="today"]').addEventListener("click", function () { state.date = todayIso; load(); });
  root.querySelector('[data-cal="prev"]').addEventListener("click", function () { step(-1); });
  root.querySelector('[data-cal="next"]').addEventListener("click", function () { step(1); });
  function step(direction) {
    const d = parse(state.date);
    if (state.view === "week") state.date = iso(addDays(d, 7 * direction));
    else state.date = iso(new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + direction, 1)));
    load();
  }
  root.querySelectorAll("[data-view]").forEach(function (button) {
    button.addEventListener("click", function () { state.view = button.dataset.view; load(); });
  });
  subjectSelect.addEventListener("change", function () { state.subject_id = subjectSelect.value; load(); });
  tutorSelect.addEventListener("change", function () { state.tutor_id = tutorSelect.value; load(); });
  // Left and right arrow keys move a week (or month) when focus isn't in a form field.
  document.addEventListener("keydown", function (event) {
    if (dialog.open || event.target.closest("input, select, textarea")) return;
    if (event.key === "ArrowLeft") step(-1);
    if (event.key === "ArrowRight") step(1);
  });

  PH.api("/subjects").then(function (data) {
    data.subjects.forEach(function (s) { subjectSelect.append(PH.el("option", { value: String(s.id), text: s.code + " · " + s.title })); });
    subjectSelect.value = state.subject_id;
  }).catch(function () { /* the calendar still works without the subject filter */ });
  load();
});
