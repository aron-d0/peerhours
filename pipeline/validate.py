"""Stage 2, Validate: refuse rows that are wrong, each with a reason."""

from db import query_all
from errors import RowRejected
from pipeline.stage import RowCheckingStage
from services.timeutil import parse_date, parse_time, today
from services.validation import EMAIL_PATTERN

MIN_MINUTES, MAX_MINUTES = 15, 240
SIGNED_VALUES = {"yes", "y", "signed", "true", "1"}


class ValidateStage(RowCheckingStage):
    name = "Validate"
    description = "Check every field; reject unknown people or subjects, impossible times, Sundays, holidays, unsigned logs."

    def process(self, records):
        conn = self.context.conn
        # Load the lookups once, not once per row.
        holders = "SELECT u.email FROM users u JOIN user_roles r ON r.user_id = u.id WHERE r.role = ?"
        self._tutors = {row["email"].lower() for row in query_all(conn, holders, ("tutor",))}
        self._tutees = {row["email"].lower() for row in query_all(conn, holders, ("tutee",))}
        self._subjects = {row["code"].upper() for row in query_all(conn, "SELECT code FROM subjects")}
        return super().process(records)

    def check_row(self, row):
        number = row["_row"]
        for column in ("tutor_email", "tutee_email", "subject_code", "session_date", "start_time", "end_time"):
            if not (row.get(column) or "").strip():
                raise RowRejected(number, f"{column} is empty")

        tutor_email = row["tutor_email"].strip().lower()
        tutee_email = row["tutee_email"].strip().lower()
        if not EMAIL_PATTERN.match(tutor_email):
            raise RowRejected(number, f"tutor e-mail '{row['tutor_email'].strip()}' is not an e-mail address")
        if tutor_email not in self._tutors:
            raise RowRejected(number, f"no tutor account for {tutor_email}")
        if tutee_email not in self._tutees:
            raise RowRejected(number, f"no tutee account for {tutee_email}")
        if tutee_email == tutor_email:
            raise RowRejected(number, "the tutor and the tutee are the same person")
        if row["subject_code"].strip().upper().replace(" ", "") not in self._subjects:
            raise RowRejected(number, f"unknown subject code '{row['subject_code'].strip()}'")

        day = parse_date(row["session_date"])
        if day is None:
            raise RowRejected(number, f"'{row['session_date'].strip()}' is not a real date (use YYYY-MM-DD)")
        if day > today():
            raise RowRejected(number, f"{day} is in the future; logs are for sessions that already happened")
        if day.weekday() == 6:
            raise RowRejected(number, f"{day} is a Sunday; the tutoring center is closed")
        holiday = self.context.holidays.get(day.isoformat())
        if holiday:
            raise RowRejected(number, f"{day} is a holiday ({holiday}); campus was closed")

        start, end = parse_time(row["start_time"]), parse_time(row["end_time"])
        if start is None or end is None:
            raise RowRejected(number, f"times '{row['start_time'].strip()}'–'{row['end_time'].strip()}' are not valid (use 13:30)")
        if end <= start:
            raise RowRejected(number, "end time is not after the start time")
        if not MIN_MINUTES <= end - start <= MAX_MINUTES:
            raise RowRejected(number, f"a {end - start}-minute session is outside the {MIN_MINUTES}–{MAX_MINUTES} minute range")

        if (row.get("tutee_signed") or "").strip().lower() not in SIGNED_VALUES:
            raise RowRejected(number, "the tutee did not sign this log, so the hours can't count")
        return row
