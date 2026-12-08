"""Subject catalog: reading it and the coordinator's changes to it."""

from db import query_all, query_one, transaction
from errors import ConflictError, NotFound, ValidationError
from models.subjects import prerequisite_chain, would_create_cycle
from services import audit
from services.validation import Form


def prerequisite_map(conn):
    """{subject_id: prerequisite_id or None} for the whole catalog (one query)."""
    return {row["id"]: row["prerequisite_id"] for row in query_all(conn, "SELECT id, prerequisite_id FROM subjects")}


def list_subjects(conn):
    rows = query_all(
        conn,
        """SELECT s.id, s.code, s.title, s.prerequisite_id, p.code AS prerequisite_code,
                  (SELECT COUNT(*) FROM tutor_subjects ts JOIN users u ON u.id = ts.tutor_id
                    WHERE ts.subject_id = s.id AND u.is_active = 1) AS tutor_count
             FROM subjects s LEFT JOIN subjects p ON p.id = s.prerequisite_id
            ORDER BY s.code""",
    )
    prerequisites = prerequisite_map(conn)
    codes = {row["id"]: row["code"] for row in rows}
    subjects = []
    for row in rows:
        item = dict(row)
        item["chain"] = [codes[i] for i in prerequisite_chain(row["id"], prerequisites)]
        subjects.append(item)
    return subjects


def get_subject(conn, subject_id):
    row = query_one(conn, "SELECT id, code, title, prerequisite_id FROM subjects WHERE id = ?", (subject_id,))
    if row is None:
        raise NotFound("That subject doesn't exist.")
    return dict(row)


def _read_form(conn, data, subject_id=None):
    form = Form(data)
    code = form.text("code", "Code", min_len=2, max_len=12)
    title = form.text("title", "Title", min_len=3, max_len=100)
    prerequisite_id = form.integer("prerequisite_id", "Prerequisite", minimum=1, maximum=10**9, required=False)
    form.check()

    code = code.upper().replace(" ", "")
    if not code.replace("-", "").isalnum():
        raise ValidationError("Please fix the highlighted fields.", {"code": "Code can only use letters, numbers and hyphens."})
    duplicate = query_one(conn, "SELECT id FROM subjects WHERE code = ? AND id IS NOT ?", (code, subject_id))
    if duplicate:
        raise ConflictError(f"There is already a subject with code {code}.", {"code": "This code is taken."})
    if prerequisite_id is not None:
        get_subject(conn, prerequisite_id)  # 404 if it doesn't exist
        if subject_id is not None and would_create_cycle(subject_id, prerequisite_id, prerequisite_map(conn)):
            raise ConflictError(
                "That prerequisite would make the subjects require each other in a loop.",
                {"prerequisite_id": "Choose a subject that doesn't already depend on this one."},
            )
    return code, title, prerequisite_id


def create_subject(conn, actor, data):
    code, title, prerequisite_id = _read_form(conn, data)
    with transaction(conn):
        cursor = conn.execute(
            "INSERT INTO subjects (code, title, prerequisite_id) VALUES (?, ?, ?)", (code, title, prerequisite_id)
        )
        audit.record(conn, actor.id, "subject.create", f"subject:{cursor.lastrowid}", {"code": code})
    return get_subject(conn, cursor.lastrowid)


def update_subject(conn, actor, subject_id, data):
    get_subject(conn, subject_id)
    code, title, prerequisite_id = _read_form(conn, data, subject_id)
    with transaction(conn):
        conn.execute(
            "UPDATE subjects SET code = ?, title = ?, prerequisite_id = ? WHERE id = ?",
            (code, title, prerequisite_id, subject_id),
        )
        audit.record(conn, actor.id, "subject.update", f"subject:{subject_id}", {"code": code, "title": title})
    return get_subject(conn, subject_id)


def delete_subject(conn, actor, subject_id):
    subject = get_subject(conn, subject_id)
    # Requests and hour logs point at the subject; deleting it would erase
    # what those sessions were about. Tutor qualifications can just go.
    in_use = query_one(
        conn,
        "SELECT (SELECT COUNT(*) FROM requests WHERE subject_id = ?) + (SELECT COUNT(*) FROM session_logs WHERE subject_id = ?) AS n",
        (subject_id, subject_id),
    )["n"]
    if in_use:
        raise ConflictError(f"{subject['code']} is used by {in_use} session record(s), so it can't be deleted.")
    with transaction(conn):
        conn.execute("DELETE FROM subjects WHERE id = ?", (subject_id,))
        audit.record(conn, actor.id, "subject.delete", f"subject:{subject_id}", {"code": subject["code"]})
