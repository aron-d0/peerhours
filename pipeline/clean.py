"""Stage 3, Clean: put every value in one standard form and drop duplicates."""

from errors import RowRejected
from pipeline.stage import RowCheckingStage
from services.text import clean_text
from services.timeutil import parse_date, parse_time


class CleanStage(RowCheckingStage):
    name = "Clean"
    description = "Trim and normalise values (e-mail case, subject codes, times) and remove duplicate rows."

    def process(self, records):
        # A set of rows already seen. The same paper page typed in twice is
        # the most common mistake, and a set answers "seen it?" instantly.
        self._seen = set()
        self._first_row = {}
        return super().process(records)

    def check_row(self, row):
        cleaned = {
            "_row": row["_row"],
            "tutor_email": row["tutor_email"].strip().lower(),
            "tutee_email": row["tutee_email"].strip().lower(),
            "subject_code": row["subject_code"].strip().upper().replace(" ", ""),
            "session_date": parse_date(row["session_date"]).isoformat(),
            "start_minute": parse_time(row["start_time"]),
            "end_minute": parse_time(row["end_time"]),
            "notes": clean_text(row.get("notes") or "")[:300],
        }
        key = (cleaned["tutor_email"], cleaned["tutee_email"], cleaned["session_date"], cleaned["start_minute"])
        if key in self._seen:
            raise RowRejected(row["_row"], f"duplicate of row {self._first_row[key]} (same tutor, tutee, date and start)")
        self._seen.add(key)
        self._first_row[key] = row["_row"]
        return cleaned
