"""The general calendar: holidays, tutors' free times and your own sessions.

Free time is worked out, not stored. For each day in the range:

    a tutor's weekly free blocks for that weekday           (availability)
  − the times they already hold (pending or scheduled,
    as tutor or as tutee)                                   (requests)
  − the past, Sundays, holidays and days past the booking window
  = what can still be booked

and then cut into 30-minute slots. The week view shows, per slot, which
tutors are free and for how long. The month view only needs a count of
free tutors per day, so it skips the slot lists (a month of them would
be hundreds of kilobytes).

Every rule here is one the booking form already enforces, so the
calendar never offers a time that booking would then refuse.
"""

from datetime import timedelta

from db import query_all
from errors import ValidationError
from models.request import BOOK_AHEAD_DAYS, CAMPUS_CLOSE, CAMPUS_OPEN, DURATION_MIN, SLOT_HOLDING_STATUSES, STATUS_LABELS
from models.subjects import covered_subjects
from services.holidays import holidays_for
from services.subjects import prerequisite_map
from services.timeutil import format_time, now_minute, parse_date, today
from services.tutors import IS_TUTOR

SLOT = 30  # minutes; also the shortest session (DURATION_MIN)
LIMITS = {"week": 7, "month": 42}  # most days one call may ask for
HOLDING = tuple(SLOT_HOLDING_STATUSES)
SHOWN_STATUSES = ("pending", "scheduled", "logged", "confirmed", "disputed")


def _read_range(args):
    view = args.get("view", "week")
    if view not in LIMITS:
        raise ValidationError("Please fix the highlighted fields.", {"view": "View must be 'week' or 'month'."})
    start, end = parse_date(args.get("from", "")), parse_date(args.get("to", ""))
    fields = {}
    if start is None:
        fields["from"] = "Give a start date like 2026-12-14."
    if end is None:
        fields["to"] = "Give an end date like 2026-12-20."
    if not fields and end < start:
        fields["to"] = "The end date can't be before the start date."
    if not fields and (end - start).days + 1 > LIMITS[view]:
        fields["to"] = f"The {view} view shows at most {LIMITS[view]} days at a time."
    if fields:
        raise ValidationError("Please fix the highlighted fields.", fields)
    return view, start, end


def _optional_id(args, name, label):
    raw = args.get(name)
    if raw in (None, ""):
        return None
    if not str(raw).isdigit() or int(raw) < 1:
        raise ValidationError("Please fix the highlighted fields.", {name: f"Choose a {label} from the list."})
    return int(raw)


def free_intervals(windows, busy, open_from=CAMPUS_OPEN):
    """Subtract busy times from free windows: [(start, end)] minus [(start, end)].

    Pieces shorter than the shortest session are dropped, since nobody
    could book them. Both lists are minutes after midnight.
    """
    result = []
    for w_start, w_end in windows:
        pieces = [(max(w_start, open_from), w_end)]
        for b_start, b_end in busy:
            next_pieces = []
            for p_start, p_end in pieces:
                if b_end <= p_start or b_start >= p_end:  # no overlap: keep it whole
                    next_pieces.append((p_start, p_end))
                    continue
                if b_start > p_start:
                    next_pieces.append((p_start, b_start))
                if b_end < p_end:
                    next_pieces.append((b_end, p_end))
            pieces = next_pieces
        result.extend((s, e) for s, e in pieces if e - s >= DURATION_MIN)
    return sorted(result)


def _round_up(minute, step=SLOT):
    return -(-minute // step) * step


def build_calendar(conn, viewer, args):
    view, start, end = _read_range(args)
    subject_id = _optional_id(args, "subject_id", "subject")
    tutor_id = _optional_id(args, "tutor_id", "tutor")
    current, minute_now = today(), now_minute()
    last_bookable = current + timedelta(days=BOOK_AHEAD_DAYS)

    # Holidays for every year the range touches (December views reach into January).
    holiday_source, holidays = "api", {}
    for year in sorted({start.year, end.year}):
        source, items = holidays_for(year)
        if source != "api":
            holiday_source = "fallback"
        holidays.update({item["date"]: item["name"] for item in items})

    # Which tutors: active, holding the tutor role, teaching the subject
    # (directly or through a later subject that needs it), never yourself as a tutee.
    tutors = query_all(conn, f"SELECT id, full_name FROM users WHERE {IS_TUTOR} AND is_active = 1 ORDER BY full_name")
    if subject_id is not None:
        prerequisites = prerequisite_map(conn)
        qualified = {}
        for row in query_all(conn, "SELECT tutor_id, subject_id FROM tutor_subjects"):
            qualified.setdefault(row["tutor_id"], set()).add(row["subject_id"])
        tutors = [t for t in tutors if subject_id in covered_subjects(qualified.get(t["id"], set()), prerequisites)]
    if viewer.role == "tutee":
        tutors = [t for t in tutors if t["id"] != viewer.id]
    choices = [{"id": t["id"], "full_name": t["full_name"]} for t in tutors]
    if tutor_id is not None:
        tutors = [t for t in tutors if t["id"] == tutor_id]
    names = {t["id"]: t["full_name"] for t in tutors}

    windows = {}
    if names:
        marks = ",".join("?" for _ in names)
        for row in query_all(conn, f"SELECT tutor_id, weekday, start_minute, end_minute FROM availability WHERE tutor_id IN ({marks})", tuple(names)):
            windows.setdefault((row["tutor_id"], row["weekday"]), []).append((row["start_minute"], row["end_minute"]))

    busy = {}
    for row in query_all(
        conn,
        f"""SELECT tutor_id, tutee_id, session_date, start_minute, duration_minutes FROM requests
             WHERE session_date BETWEEN ? AND ? AND status IN ({','.join('?' for _ in HOLDING)})""",
        (start.isoformat(), end.isoformat(), *HOLDING),
    ):
        slot = (row["start_minute"], row["start_minute"] + row["duration_minutes"])
        for person in (row["tutor_id"], row["tutee_id"]):  # a tutor getting help then is busy too
            busy.setdefault((person, row["session_date"]), []).append(slot)

    days, slots = [], []
    day = start
    while day <= end:
        iso = day.isoformat()
        holiday = holidays.get(iso)
        closed = None
        if day.weekday() == 6:
            closed = "Closed on Sundays"
        elif holiday:
            closed = f"Closed: {holiday}"
        elif day < current:
            closed = "Past"
        elif day > last_bookable:
            closed = f"Booking opens {BOOK_AHEAD_DAYS} days ahead"

        free_tutors = 0
        day_slots = {}
        if closed is None:
            opens = CAMPUS_OPEN if day > current else max(CAMPUS_OPEN, _round_up(minute_now + 1))
            # A tutee can't book over their own sessions either, so those times aren't offered.
            own = busy.get((viewer.id, iso), []) if viewer.role == "tutee" else []
            for tid, name in names.items():
                pieces = free_intervals(windows.get((tid, day.weekday()), []), busy.get((tid, iso), []) + own, opens)
                if pieces:
                    free_tutors += 1
                if view != "week":
                    continue
                for p_start, p_end in pieces:
                    minute = _round_up(p_start)
                    while minute + SLOT <= p_end:
                        day_slots.setdefault(minute, []).append({"id": tid, "full_name": name, "free_until": p_end, "free_until_label": format_time(p_end)})
                        minute += SLOT
        days.append({"date": iso, "weekday": day.weekday(), "holiday": holiday, "closed": closed, "free_tutors": free_tutors})
        for minute in sorted(day_slots):
            slots.append({"date": iso, "start_minute": minute, "label": format_time(minute), "tutors": day_slots[minute]})
        day += timedelta(days=1)

    return {
        "view": view,
        "from": start.isoformat(),
        "to": end.isoformat(),
        "today": current.isoformat(),
        "campus": {"open": CAMPUS_OPEN, "close": CAMPUS_CLOSE, "slot": SLOT},
        "holiday_source": holiday_source,
        "days": days,
        "slots": slots,
        "sessions": _sessions(conn, viewer, start, end),
        "tutors": choices,
    }


def _sessions(conn, viewer, start, end):
    """Your own sessions in the range. A coordinator sees everyone's upcoming ones."""
    marks = ",".join("?" for _ in SHOWN_STATUSES)
    sql = f"""SELECT r.id, r.session_date, r.start_minute, r.duration_minutes, r.status, r.tutee_id, r.tutor_id,
                     s.code AS subject_code, tutee.full_name AS tutee_name, tutor.full_name AS tutor_name
                FROM requests r JOIN subjects s ON s.id = r.subject_id
                JOIN users tutee ON tutee.id = r.tutee_id JOIN users tutor ON tutor.id = r.tutor_id
               WHERE r.session_date BETWEEN ? AND ? AND r.status IN ({marks})"""
    params = [start.isoformat(), end.isoformat(), *SHOWN_STATUSES]
    if viewer.role != "coordinator":
        sql += " AND (r.tutee_id = ? OR r.tutor_id = ?)"
        params += [viewer.id, viewer.id]
    rows = query_all(conn, sql + " ORDER BY r.session_date, r.start_minute", params)
    sessions = []
    for row in rows:
        end_minute = row["start_minute"] + row["duration_minutes"]
        if viewer.role == "coordinator":
            with_whom = f"{row['tutee_name']} with {row['tutor_name']}"
        elif row["tutee_id"] == viewer.id:
            with_whom = f"with {row['tutor_name']}"
        else:
            with_whom = f"tutoring {row['tutee_name']}"
        sessions.append({
            "id": row["id"],
            "date": row["session_date"],
            "start_minute": row["start_minute"],
            "end_minute": end_minute,
            "time_label": f"{format_time(row['start_minute'])}–{format_time(end_minute)}",
            "subject_code": row["subject_code"],
            "status": row["status"],
            "status_label": STATUS_LABELS[row["status"]],
            "with": with_whom,
        })
    return sessions
