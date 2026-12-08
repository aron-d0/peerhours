"""Stage 5, Store: save the records and write the processed files."""

import csv

from db import transaction
from pipeline.stage import PipelineStage


class StoreStage(PipelineStage):
    name = "Store"
    description = "Insert the hours into session_logs (skipping ones already imported) and write data/processed/ files."

    def process(self, records):
        conn = self.context.conn
        stored = []
        with transaction(conn):
            for record in records:
                # INSERT OR IGNORE skips a row whose import_key is already
                # saved, so running the pipeline twice is safe.
                cursor = conn.execute(
                    """INSERT OR IGNORE INTO session_logs
                           (tutor_id, tutee_id, subject_id, session_date, minutes, notes, source, counted, import_key)
                       VALUES (?, ?, ?, ?, ?, ?, 'paper', 1, ?)""",
                    (record["tutor_id"], record["tutee_id"], record["subject_id"], record["session_date"],
                     record["minutes"], record["notes"], record["import_key"]),
                )
                if cursor.rowcount:
                    stored.append(record)

        already = len(records) - len(stored)
        self.result.message = f"{len(stored)} new, {already} already imported before."
        self._write_files(records)
        return stored

    def _write_files(self, records):
        out_dir = self.context.processed_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        columns = ("_row", "tutor_id", "tutee_id", "subject_id", "session_date", "minutes", "notes", "import_key")
        with open(out_dir / "clean_session_logs.csv", "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=columns)
            writer.writeheader()
            writer.writerows(records)
        with open(out_dir / "rejected_rows.csv", "w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(("row", "stage", "reason"))
            writer.writerows(sorted(self.context.rejections))
