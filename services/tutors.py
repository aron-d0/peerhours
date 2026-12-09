"""Tutor profiles (subjects and free times) and finding tutors for a request."""

from datetime import timedelta

from db import query_all, query_one, transaction
from errors import NotFound, ValidationError
from models.matching import Candidate, Matcher
from models.request import CAMPUS_CLOSE, CAMPUS_OPEN, SLOT_HOLDING_STATUSES
from models.subjects import covered_subjects
from services import audit
from services.subjects import prerequisite_map
from services.timeutil import WEEKDAY_NAMES, format_clock, format_time, parse_time
from services.validation import Form

MAX_WINDOWS = 14
MIN_WINDOW_MINUTES = 30
HOLDING = tuple(SLOT_HOLDING_STATUSES)
HOLDING_SQL = ",".join("?" for _ in HOLDING)

# Tutors are the accounts that hold the tutor role (some are also tutees).
IS_TUTOR = "id IN (SELECT user_id FROM user_roles WHERE role = 'tutor')"


def _availability(conn, tutor_ids):
    rows = query_all(
        conn,
        f"SELECT tutor_id, weekday, start_minute, end_minute FROM availability WHERE tutor_id IN ({','.join('?' for _ in tutor_ids)}) ORDER BY weekday, start_minute",
        tuple(tutor_ids),
    ) if tutor_ids else []
    by_tutor = {}
    for row in rows:
        by_tutor.setdefault(row["tutor_id"], []).append(
            {
                "weekday": row["weekday"],
                "day": WEEKDAY_NAMES[row["weekday"]],
                "start": format_clock(row["start_minute"]),
                "end": format_clock(row["end_minute"]),
                "label": f"{format_time(row['start_minute'])}–{format_time(row['end_minute'])}",
                "start_minute": row["start_minute"],
                "end_minute": row["end_minute"],
            }
        )
    return by_tutor


def _subjects(conn, tutor_ids):
    rows = query_all(
        conn,
        f"""SELECT ts.tutor_id, s.id, s.code, s.title FROM tutor_subjects ts JOIN subjects s ON s.id = ts.subject_id
             WHERE ts.tutor_id IN ({','.join('?' for _ in tutor_ids)}) ORDER BY s.code""",
        tuple(tutor_ids),
    ) if tutor_ids else []
    by_tutor = {}
    for row in rows:
        by_tutor.setdefault(row["tutor_id"], []).append({"id": row["id"], "code": row["code"], "title": row["title"]})
    return by_tutor


def list_tutors(conn, subject_id=None):
    rows = query_all(
        conn,
        f"SELECT id, full_name, program, year_level, bio FROM users WHERE {IS_TUTOR} AND is_active = 1 ORDER BY full_name",
    )
    ids = [row["id"] for row in rows]
    subjects, availability = _subjects(conn, ids), _availability(conn, ids)
    tutors = []
    for row in rows:
        item = dict(row)
        item["subjects"] = subjects.get(row["id"], [])
        item["availability"] = availability.get(row["id"], [])
        if subject_id is None or any(s["id"] == subject_id for s in item["subjects"]):
            tutors.append(item)
    return tutors


def get_tutor(conn, tutor_id):
    row = query_one(
        conn,
        f"SELECT id, full_name, email, program, year_level, bio FROM users WHERE id = ? AND {IS_TUTOR}",
        (tutor_id,),
    )
    if row is None:
        raise NotFound("That tutor doesn't exist.")
    tutor = dict(row)
    tutor["subjects"] = _subjects(conn, [tutor_id]).get(tutor_id, [])
    tutor["availability"] = _availability(conn, [tutor_id]).get(tutor_id, [])
    return tutor


def _read_windows(form, raw):
    if not isinstance(raw, list):
        form.error("availability", "Free times must be a list.")
        return []
    if len(raw) > MAX_WINDOWS:
        form.error("availability", f"Add at most {MAX_WINDOWS} free-time blocks.")
        return []
    windows = []
    for position, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            form.error("availability", f"Block {position} is not valid.")
            continue
        weekday = item.get("weekday")
        start, end = parse_time(item.get("start", "")), parse_time(item.get("end", ""))
        if isinstance(weekday, bool) or weekday not in range(6):
            form.error("availability", f"Block {position}: choose a day from Monday to Saturday.")
            continue
        if start is None or end is None:
            form.error("availability", f"Block {position}: enter start and end times like 13:00.")
            continue
        if end - start < MIN_WINDOW_MINUTES:
            form.error("availability", f"Block {position}: the end must be at least {MIN_WINDOW_MINUTES} minutes after the start.")
            continue
        if start < CAMPUS_OPEN or end > CAMPUS_CLOSE:
            form.error("availability", f"Block {position}: keep it within campus hours (7:00 AM–7:00 PM).")
            continue
        windows.append((weekday, start, end))

    # Overlapping blocks on the same day are almost always a typo. Sorting
    # by (day, start) puts any overlap right next to each other.
    windows.sort()
    for previous, current in zip(windows, windows[1:]):
        if previous[0] == current[0] and current[1] < previous[2]:
            form.error("availability", f"Two {WEEKDAY_NAMES[current[0]]} blocks overlap. Merge them into one.")
            break
    return windows


def update_own_profile(conn, tutor, data):
    form = Form(data)
    bio = form.text("bio", "About you", min_len=0, max_len=300, required=False)
    subject_ids = form.id_list("subject_ids", "Subjects", max_items=12)
    windows = _read_windows(form, data.get("availability"))
    if not subject_ids and "subject_ids" not in form.errors:
        form.error("subject_ids", "Choose at least one subject you can tutor.")
    if subject_ids:
        found = {row["id"] for row in query_all(conn, f"SELECT id FROM subjects WHERE id IN ({','.join('?' for _ in subject_ids)})", tuple(subject_ids))}
        missing = set(subject_ids) - found
        if missing:
            form.error("subject_ids", "One of the chosen subjects no longer exists. Reload the page.")
    form.check()

    with transaction(conn):
        conn.execute("UPDATE users SET bio = ? WHERE id = ?", (bio or "", tutor.id))
        conn.execute("DELETE FROM tutor_subjects WHERE tutor_id = ?", (tutor.id,))
        conn.executemany("INSERT INTO tutor_subjects (tutor_id, subject_id) VALUES (?, ?)", [(tutor.id, s) for s in subject_ids])
        conn.execute("DELETE FROM availability WHERE tutor_id = ?", (tutor.id,))
        conn.executemany(
            "INSERT INTO availability (tutor_id, weekday, start_minute, end_minute) VALUES (?, ?, ?, ?)",
            [(tutor.id, *window) for window in windows],
        )
        audit.record(conn, tutor.id, "tutor.profile", f"user:{tutor.id}", {"subjects": len(subject_ids), "blocks": len(windows)})
    return get_tutor(conn, tutor.id)


def find_matches(conn, query, exclude_request_id=None, tutee_id=None):
    """Rank every active tutor for this request (see models/matching.py).

    The tutee asking is left out: a student who is also a tutor never sees
    themselves in their own results.
    """
    tutors = query_all(
        conn,
        f"SELECT id, full_name, program, year_level, bio FROM users WHERE {IS_TUTOR} AND is_active = 1 AND id IS NOT ?",
        (tutee_id,),
    )
    if not tutors:
        return []
    ids = [row["id"] for row in tutors]
    prerequisites = prerequisite_map(conn)
    qualified = {}
    for row in query_all(conn, "SELECT tutor_id, subject_id FROM tutor_subjects"):
        qualified.setdefault(row["tutor_id"], set()).add(row["subject_id"])
    availability = _availability(conn, ids)

    day_iso = query.day.isoformat()
    busy = {}
    for row in query_all(
        conn,
        f"SELECT tutor_id, tutee_id, start_minute, duration_minutes FROM requests WHERE session_date = ? AND status IN ({HOLDING_SQL}) AND id IS NOT ?",
        (day_iso, *HOLDING, exclude_request_id),
    ):
        slot = (row["start_minute"], row["start_minute"] + row["duration_minutes"])
        busy.setdefault(row["tutor_id"], []).append(slot)
        busy.setdefault(row["tutee_id"], []).append(slot)  # a tutor who is getting help then is busy too

    monday = query.day - timedelta(days=query.day.weekday())
    sunday = monday + timedelta(days=6)
    load = {
        row["tutor_id"]: row["n"]
        for row in query_all(
            conn,
            f"SELECT tutor_id, COUNT(*) AS n FROM requests WHERE session_date BETWEEN ? AND ? AND status IN ({HOLDING_SQL}) AND id IS NOT ? GROUP BY tutor_id",
            (monday.isoformat(), sunday.isoformat(), *HOLDING, exclude_request_id),
        )
    }

    weekday = query.day.weekday()
    candidates = []
    subject_lists = _subjects(conn, ids)
    for row in tutors:
        depth = covered_subjects(qualified.get(row["id"], set()), prerequisites).get(query.subject_id)
        tutor = dict(row)
        tutor["subjects"] = subject_lists.get(row["id"], [])
        candidates.append(
            Candidate(
                tutor=tutor,
                subject_depth=depth,
                windows=tuple((w["start_minute"], w["end_minute"]) for w in availability.get(row["id"], []) if w["weekday"] == weekday),
                busy=tuple(busy.get(row["id"], [])),
                weekly_load=load.get(row["id"], 0),
            )
        )
    return Matcher().rank(candidates, query)


def ensure_subject_exists(conn, subject_id):
    if not query_one(conn, "SELECT 1 FROM subjects WHERE id = ?", (subject_id,)):
        raise ValidationError("Please fix the highlighted fields.", {"subject_id": "Choose a subject from the list."})
