// Landing page: upcoming holidays from our /api/holidays (which calls Nager.Date).
document.addEventListener("DOMContentLoaded", async function () {
  const box = document.querySelector("[data-holidays]");
  if (!box) return;
  try {
    const data = await PH.api("/holidays");
    box.innerHTML = "";
    if (data.message) box.append(PH.el("p", { className: "notice warn", text: data.message }));
    const upcoming = data.holidays.slice(0, 8);
    if (!upcoming.length) {
      box.append(PH.el("p", { className: "empty", text: "No more holidays this year." }));
      return;
    }
    const list = PH.el("ul", { className: "holiday-list" });
    upcoming.forEach(function (h) {
      const p = PH.dateParts(h.date);
      list.append(PH.el("li", {}, [PH.el("time", { datetime: h.date, text: p.weekday + " " + p.month + " " + p.day }), PH.el("span", { text: h.name })]));
    });
    box.append(list);
  } catch (error) {
    box.innerHTML = "";
    box.append(PH.el("p", { className: "notice warn", text: "The holiday calendar couldn't load right now. Booking still blocks the fixed-date holidays." }));
  }
});
