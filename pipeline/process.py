"""Stage 4, Process: turn clean rows into service-hour records with totals."""

from db import query_all
from models.hours import tier_for
from pipeline.stage import PipelineStage
from services.timeutil import format_duration


class ProcessStage(PipelineStage):
    name = "Process"
    description = "Compute minutes per session, link people and subjects by ID, and total the hours per tutor."

    def process(self, records):
        conn = self.context.conn
        users = {row["email"].lower(): row["id"] for row in query_all(conn, "SELECT id, email FROM users")}
        subjects = {row["code"].upper(): row["id"] for row in query_all(conn, "SELECT id, code FROM subjects")}

        processed = []
        totals = {}  # tutor id -> imported minutes in this file
        for row in records:
            minutes = row["end_minute"] - row["start_minute"]
            tutor_id = users[row["tutor_email"]]
            processed.append(
                {
                    "_row": row["_row"],
                    "tutor_id": tutor_id,
                    "tutee_id": users[row["tutee_email"]],
                    "subject_id": subjects[row["subject_code"]],
                    "session_date": row["session_date"],
                    "minutes": minutes,
                    "notes": row["notes"],
                    # The same paper entry imported twice must not count twice;
                    # this key is UNIQUE in the database.
                    "import_key": f"paper:{row['tutor_email']}:{row['tutee_email']}:{row['session_date']}:{row['start_minute']}",
                }
            )
            totals[tutor_id] = totals.get(tutor_id, 0) + minutes

        self.context.totals = totals
        total_minutes = sum(totals.values())
        self.result.message = f"{format_duration(total_minutes)} across {len(totals)} tutor(s)."
        # Which tutors would reach a new certificate tier thanks to this file.
        self.context.tier_preview = {tutor_id: tier_for(minutes) for tutor_id, minutes in totals.items()}
        return processed
