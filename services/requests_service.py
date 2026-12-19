"""Tutoring requests: create, edit, delete, status changes and logging hours.

The rule for every write here: check first (so the user gets a clear
message), then check again inside the transaction, because another
person may have booked the same slot in the milliseconds in between.
"""

from datetime import timedelta

from db import query_all, query_one, transaction
from errors import ConflictError, NotFound, PermissionDenied, ValidationError
from models.matching import MatchQuery
from models.request import (
    BOOK_AHEAD_DAYS,
    CAMPUS_CLOSE,
    CAMPUS_OPEN,
    DURATION_MAX,
    DURATION_MIN,
    DURATION_STEP,
    LOG_MAX_OVER_PLAN,
    LOG_MIN,
    SLOT_HOLDING_STATUSES,
    STATUS_LABELS,
    allowed_actions,
    assert_transition,
)
from services import audit, payments
from services.holidays import holiday_on
from services.pricing import hourly_rate, peso, price_for
from services.timeutil import format_duration, format_time, now_minute, stamp, today
from services.tutors import ensure_subject_exists, find_matches
from services.validation import Form

HOLDING = tuple(SLOT_HOLDING_STATUSES)
HOLDING_SQL = ",".join("?" for _ in HOLDING)

REQUEST_SELECT = """
SELECT r.*, s.code AS subject_code, s.title AS subject_title,
       tutee.full_name AS tutee_name, tutee.email AS tutee_email,
       tutor.full_name AS tutor_name, tutor.email AS tutor_email,
       l.minutes AS logged_minutes, l.notes AS log_notes, l.counted AS log_counted,
       (SELECT p.status FROM payments p WHERE p.request_id = r.id AND p.status IN ('paid', 'refund_due', 'refunded')) AS paid_status,
       (SELECT MAX(p.id) FROM payments p WHERE p.request_id = r.id AND p.status = 'pending') AS pending_payment_id
  FROM requests r
  JOIN subjects s ON s.id = r.subject_id
  JOIN users tutee ON tutee.id = r.tutee_id
  JOIN users tutor ON tutor.id = r.tutor_id
  LEFT JOIN session_logs l ON l.request_id = r.id
"""


def serialize(row, viewer):
    item = dict(row)
    end = row["start_minute"] + row["duration_minutes"]
    item["time_label"] = f"{format_time(row['start_minute'])}–{format_time(end)}"
    item["duration_label"] = format_duration(row["duration_minutes"])
    item["status_label"] = STATUS_LABELS.get(row["status"], row["status"])
    item["logged_label"] = format_duration(row["logged_minutes"]) if row["logged_minutes"] else None
    actions = allowed_actions(row["status"], viewer.role)
    # Logging hours has its own form (it needs the minutes), so it isn't a plain status button.
    item["actions"] = [action for action in actions if action != "logged"]
    item["can_log"] = "logged" in actions
    item["can_edit"] = viewer.role == "tutee" and row["status"] == "pending"
    item["price_label"] = peso(row["price"])
    state = payments.payment_state(row)
    item["payment"] = state
    item["payment_label"] = payments.PAYMENT_LABELS.get(state)
    item["can_pay"] = viewer.role == "tutee" and state == "unpaid"
    return item


def _load(conn, request_id):
    row = query_one(conn, REQUEST_SELECT + " WHERE r.id = ?", (request_id,))
    if row is None:
        raise NotFound("That request doesn't exist.")
    return row


def _check_access(row, user):
    if user.role == "coordinator":
        return
    if (user.role == "tutee" and row["tutee_id"] == user.id) or (user.role == "tutor" and row["tutor_id"] == user.id):
        return
    # 404 rather than 403: don't confirm that someone else's request exists.
    raise NotFound("That request doesn't exist.")


def get_request(conn, user, request_id):
    row = _load(conn, request_id)
    _check_access(row, user)
    return serialize(row, user)


def list_requests(conn, user, status=None):
    clauses, params = [], []
    if user.role == "tutee":
        clauses.append("r.tutee_id = ?")
        params.append(user.id)
    elif user.role == "tutor":
        clauses.append("r.tutor_id = ?")
        params.append(user.id)
    if status:
        if status not in STATUS_LABELS:
            raise ValidationError(f"Unknown status '{status}'.")
        clauses.append("r.status = ?")
        params.append(status)
    sql = REQUEST_SELECT + (" WHERE " + " AND ".join(clauses) if clauses else "")
    sql += " ORDER BY r.session_date DESC, r.start_minute DESC LIMIT 300"
    return [serialize(row, user) for row in query_all(conn, sql, params)]


def read_session_fields(form):
    """Fields shared by creating, editing and previewing matches."""
    subject_id = form.integer("subject_id", "Subject", minimum=1, maximum=10**9)
    day = form.date("session_date", "Date")
    start = form.time("start_time", "Start time")
    duration = form.integer("duration_minutes", "Length", minimum=DURATION_MIN, maximum=DURATION_MAX, step=DURATION_STEP)
    return subject_id, day, start, duration


def check_session_slot(form, day, start, duration):
    """Calendar rules: future, this term, not Sunday, not a holiday, campus hours."""
    if day is None or start is None or duration is None:
        return
    current = today()
    if day < current or (day == current and start <= now_minute()):
        form.error("session_date", "Choose a time that hasn't passed yet.")
    elif day > current + timedelta(days=BOOK_AHEAD_DAYS):
        form.error("session_date", f"Sessions can be booked up to {BOOK_AHEAD_DAYS} days ahead.")
    elif day.weekday() == 6:
        form.error("session_date", "The tutoring center is closed on Sundays.")
    else:
        holiday = holiday_on(day)
        if holiday:
            form.error("session_date", f"Campus is closed on {day:%B} {day.day} ({holiday}).")
    if start < CAMPUS_OPEN or start + duration > CAMPUS_CLOSE:
        form.error("start_time", "Sessions must start and end between 7:00 AM and 7:00 PM.")


def _clash(conn, person_id, day, start, end, exclude_id=None):
    """The first slot-holding request of this person that overlaps [start, end), or None.

    It looks at both sides: someone who is a tutee and a tutor can't be
    getting help and giving it at the same time.
    """
    return query_one(
        conn,
        f"""SELECT id, start_minute, duration_minutes FROM requests
             WHERE (tutee_id = ? OR tutor_id = ?) AND session_date = ? AND status IN ({HOLDING_SQL}) AND id IS NOT ?
               AND start_minute < ? AND start_minute + duration_minutes > ?""",
        (person_id, person_id, day.isoformat(), *HOLDING, exclude_id, end, start),
    )


def _assert_no_clash(conn, tutee_id, tutor_id, day, start, duration, exclude_id=None):
    end = start + duration
    # Each conflict names the field it is about, so the page shows it right there.
    if _clash(conn, tutee_id, day, start, end, exclude_id):
        raise ConflictError(
            "You already have a session at that time (getting help or tutoring). Pick another time or cancel the other one first.",
            {"start_time": "You already have a session at this time."},
        )
    if _clash(conn, tutor_id, day, start, end, exclude_id):
        raise ConflictError(
            "That tutor was just booked for that time by someone else. Pick another tutor or time.",
            {"start_time": "That tutor is already booked at this time."},
        )


def _refuse_self(tutee, tutor_id):
    # Matching already leaves you out; this stops a hand-made request too.
    if tutor_id == tutee.id:
        raise ValidationError("Please fix the highlighted fields.", {"tutor_id": "You can't book yourself as your own tutor."})


def _chosen_match(conn, tutee, tutor_id, query, exclude_id=None):
    for match in find_matches(conn, query, exclude_request_id=exclude_id, tutee_id=tutee.id):
        if match["tutor"]["id"] == tutor_id:
            return match
    raise ConflictError(
        "That tutor isn't available for this subject and time any more. Search again to see who is.",
        {"start_time": "That tutor isn't free at this time any more."},
    )


def preview_matches(conn, tutee, args):
    form = Form(dict(args))
    subject_id, day, start, duration = read_session_fields(form)
    check_session_slot(form, day, start, duration)
    form.check()
    ensure_subject_exists(conn, subject_id)
    # Say so before listing tutors: the tutee is already in a session (as tutee or tutor) then.
    if _clash(conn, tutee.id, day, start, start + duration):
        raise ConflictError(
            "You already have a session at that time (getting help or tutoring). Pick another time or cancel the other one first.",
            {"start_time": "You already have a session at this time."},
        )
    return find_matches(conn, MatchQuery(subject_id, day, start, duration), tutee_id=tutee.id)


def create_request(conn, tutee, data):
    form = Form(data)
    subject_id, day, start, duration = read_session_fields(form)
    tutor_id = form.integer("tutor_id", "Tutor", minimum=1, maximum=10**9)
    topic = form.text("topic", "What you need help with", min_len=5, max_len=200)
    check_session_slot(form, day, start, duration)
    form.check()
    ensure_subject_exists(conn, subject_id)

    query = MatchQuery(subject_id, day, start, duration)
    _refuse_self(tutee, tutor_id)
    _assert_no_clash(conn, tutee.id, tutor_id, day, start, duration)
    match = _chosen_match(conn, tutee, tutor_id, query)

    with transaction(conn):
        _assert_no_clash(conn, tutee.id, tutor_id, day, start, duration)  # the real guard, under the write lock
        cursor = conn.execute(
            """INSERT INTO requests (tutee_id, tutor_id, subject_id, topic, session_date, start_minute, duration_minutes, match_score, price)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (tutee.id, tutor_id, subject_id, topic, day.isoformat(), start, duration, match["score"], price_for(duration, hourly_rate(conn))),
        )
        request_id = cursor.lastrowid
        row = _load(conn, request_id)
        audit.record(conn, tutee.id, "request.create", f"request:{request_id}", {"tutor_id": tutor_id})
        audit.queue_email(
            conn,
            row["tutor_email"],
            f"New tutoring request: {row['subject_code']} on {day:%a %b} {day.day}",
            f"Hi {row['tutor_name'].split(' ')[0]},\n\n{tutee.full_name} asked for help with {row['subject_code']} "
            f"({row['topic']}) on {day:%A, %B} {day.day}, {format_time(start)}, for {format_duration(duration)}.\n\n"
            "Accept or decline it on your PeerHours dashboard.",
            request_id,
        )
    return serialize(_load(conn, request_id), tutee)


def edit_request(conn, tutee, request_id, data):
    row = _load(conn, request_id)
    _check_access(row, tutee)
    if tutee.role != "tutee":
        raise PermissionDenied("Only the tutee who made a request can edit it.")
    if row["status"] != "pending":
        raise ConflictError("Only requests still waiting for the tutor can be edited. Cancel this one and make a new request instead.")

    merged = {
        "subject_id": row["subject_id"],
        "tutor_id": row["tutor_id"],
        "topic": row["topic"],
        "session_date": row["session_date"],
        "start_time": f"{row['start_minute'] // 60:02d}:{row['start_minute'] % 60:02d}",
        "duration_minutes": row["duration_minutes"],
    }
    if not isinstance(data, dict):
        raise ValidationError("Send the details as a JSON object.")
    merged.update({key: value for key, value in data.items() if key in merged})

    form = Form(merged)
    subject_id, day, start, duration = read_session_fields(form)
    tutor_id = form.integer("tutor_id", "Tutor", minimum=1, maximum=10**9)
    topic = form.text("topic", "What you need help with", min_len=5, max_len=200)
    check_session_slot(form, day, start, duration)
    form.check()
    ensure_subject_exists(conn, subject_id)

    query = MatchQuery(subject_id, day, start, duration)
    _refuse_self(tutee, tutor_id)
    _assert_no_clash(conn, tutee.id, tutor_id, day, start, duration, exclude_id=request_id)
    match = _chosen_match(conn, tutee, tutor_id, query, exclude_id=request_id)

    with transaction(conn):
        current = query_one(conn, "SELECT status FROM requests WHERE id = ?", (request_id,))
        if current["status"] != "pending":
            raise ConflictError("The tutor answered this request while you were editing it. Reload to see the change.")
        _assert_no_clash(conn, tutee.id, tutor_id, day, start, duration, exclude_id=request_id)
        conn.execute(
            """UPDATE requests SET subject_id = ?, tutor_id = ?, topic = ?, session_date = ?, start_minute = ?,
                      duration_minutes = ?, match_score = ?, price = ?, updated_at = ? WHERE id = ?""",
            (subject_id, tutor_id, topic, day.isoformat(), start, duration, match["score"],
             price_for(duration, hourly_rate(conn)), stamp(), request_id),
        )
        audit.record(conn, tutee.id, "request.edit", f"request:{request_id}")
    return serialize(_load(conn, request_id), tutee)


def delete_request(conn, user, request_id):
    row = _load(conn, request_id)
    _check_access(row, user)
    if user.role != "tutee":
        raise PermissionDenied("Only the tutee who made a request can delete it.")
    if row["status"] != "pending":
        # Once a tutor has answered, the record is part of someone's history; cancelling keeps it.
        raise ConflictError("Only requests still waiting for the tutor can be deleted. Cancel it instead.")
    with transaction(conn):
        conn.execute("DELETE FROM outbox WHERE request_id = ?", (request_id,))
        conn.execute("DELETE FROM requests WHERE id = ? AND status = 'pending'", (request_id,))
        audit.record(conn, user.id, "request.delete", f"request:{request_id}")


def _session_started(row):
    current = today().isoformat()
    return row["session_date"] < current or (row["session_date"] == current and row["start_minute"] <= now_minute())


def change_status(conn, user, request_id, data):
    form = Form(data)
    wanted = form.text("status", "Status", max_len=20)
    note = form.text("note", "Note", min_len=0, max_len=200, required=False) or ""
    form.check()

    row = _load(conn, request_id)
    _check_access(row, user)
    if wanted == "logged":
        raise ValidationError("Use the log-hours form to record how long the session took.")
    assert_transition(row["status"], wanted, user.role)

    if wanted == "scheduled" and _session_started(row):
        raise ConflictError("This session's start time has passed, so it can't be accepted. Decline it instead.")
    if wanted == "no_show" and not _session_started(row):
        raise ConflictError("You can only mark a no-show once the session's start time has passed.")
    if wanted == "declined" and len(note) < 3:
        raise ValidationError("Please fix the highlighted fields.", {"note": "Tell the tutee briefly why (e.g. 'exam that day')."})

    with transaction(conn):
        # Re-read under the lock: the other person may have changed it a moment ago.
        current = query_one(conn, "SELECT status FROM requests WHERE id = ?", (request_id,))["status"]
        assert_transition(current, wanted, user.role)
        if wanted == "scheduled":
            day = row["session_date"]
            end = row["start_minute"] + row["duration_minutes"]
            # Either side counts: a tutor who also gets help can't accept a
            # session that overlaps one they booked as a tutee.
            other = query_one(
                conn,
                "SELECT id FROM requests WHERE (tutor_id = ? OR tutee_id = ?) AND session_date = ? AND status = 'scheduled' AND id != ? AND start_minute < ? AND start_minute + duration_minutes > ?",
                (row["tutor_id"], row["tutor_id"], day, request_id, end, row["start_minute"]),
            )
            if other:
                raise ConflictError("You already have another session that overlaps this one.")
        conn.execute(
            "UPDATE requests SET status = ?, status_note = ?, updated_at = ? WHERE id = ?",
            (wanted, note, stamp(), request_id),
        )
        if wanted == "confirmed":
            conn.execute("UPDATE session_logs SET counted = 1 WHERE request_id = ?", (request_id,))
        elif wanted == "voided":
            conn.execute("UPDATE session_logs SET counted = 0 WHERE request_id = ?", (request_id,))
        elif wanted == "cancelled":
            payments.on_cancel(conn, request_id)  # paid, then cancelled: the coordinator owes it back
        audit.record(conn, user.id, f"request.{wanted}", f"request:{request_id}", {"from": current, "note": note})
        _notify_status(conn, row, wanted, note, user)
    return serialize(_load(conn, request_id), user)


def _notify_status(conn, row, wanted, note, actor):
    when = f"{row['session_date']}, {format_time(row['start_minute'])}"
    subject = row["subject_code"]
    tutee_first = row["tutee_name"].split(" ")[0]
    messages = {
        "scheduled": (row["tutee_email"], f"Matched: {row['tutor_name']} will tutor you in {subject}",
                      f"Hi {tutee_first},\n\n{row['tutor_name']} accepted your {subject} session on {when}."),
        "declined": (row["tutee_email"], f"Your {subject} request was declined",
                     f"Hi {tutee_first},\n\n{row['tutor_name']} can't take your {subject} session on {when}: {note}\n\nYou can search for another tutor."),
        "disputed": (row["tutor_email"], f"Hours disputed for {subject} on {row['session_date']}",
                     "The tutee disagreed with the logged hours. A coordinator will review it."),
    }
    if wanted == "cancelled":
        to = row["tutor_email"] if actor.role == "tutee" else row["tutee_email"]
        messages["cancelled"] = (to, f"Cancelled: {subject} session on {when}", f"The {subject} session on {when} was cancelled by {actor.full_name}.")
    if wanted in messages:
        to_email, subject_line, body = messages[wanted]
        audit.queue_email(conn, to_email, subject_line, body, row["id"])


def log_hours(conn, tutor, request_id, data):
    row = _load(conn, request_id)
    _check_access(row, tutor)
    form = Form(data)
    maximum = row["duration_minutes"] + LOG_MAX_OVER_PLAN
    minutes = form.integer("minutes", "Minutes", minimum=LOG_MIN, maximum=maximum, step=5)
    notes = form.text("notes", "Session notes", min_len=0, max_len=300, required=False) or ""
    form.check()
    assert_transition(row["status"], "logged", tutor.role)
    if not _session_started(row):
        raise ConflictError("You can log hours once the session has started.")
    if not payments.is_paid(conn, request_id):
        raise ConflictError("The tutee hasn't paid for this session yet, so it can't be logged. They can pay from their dashboard.")

    with transaction(conn):
        current = query_one(conn, "SELECT status FROM requests WHERE id = ?", (request_id,))["status"]
        assert_transition(current, "logged", tutor.role)
        conn.execute(
            """INSERT INTO session_logs (request_id, tutor_id, tutee_id, subject_id, session_date, minutes, notes, source, counted)
               VALUES (?, ?, ?, ?, ?, ?, ?, 'app', 0)""",
            (request_id, row["tutor_id"], row["tutee_id"], row["subject_id"], row["session_date"], minutes, notes),
        )
        conn.execute("UPDATE requests SET status = 'logged', updated_at = ? WHERE id = ?", (stamp(), request_id))
        audit.record(conn, tutor.id, "request.logged", f"request:{request_id}", {"minutes": minutes})
        audit.queue_email(
            conn,
            row["tutee_email"],
            f"Please confirm your {row['subject_code']} session hours",
            f"{row['tutor_name']} logged {format_duration(minutes)} for your session on {row['session_date']}. "
            "Confirm it (or dispute it) on your PeerHours dashboard.",
            request_id,
        )
    return serialize(_load(conn, request_id), tutor)
