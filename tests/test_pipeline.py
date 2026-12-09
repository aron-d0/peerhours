"""Each pipeline stage (positive, negative, boundary) and whole runs."""

import csv
import json
import os
import tempfile
from pathlib import Path

from tests.helpers import AppTestCase

from errors import PipelineError
from pipeline.acquire import EXPECTED_COLUMNS, AcquireStage
from pipeline.clean import CleanStage
from pipeline.process import ProcessStage
from pipeline.run import last_run, run_pipeline
from pipeline.serve import ServeStage
from pipeline.stage import PipelineContext, PipelineStage
from pipeline.store import StoreStage
from pipeline.validate import ValidateStage

GOOD = {"tutor_email": "tina@test.example", "tutee_email": "ana@test.example", "subject_code": "CC103",
        "session_date": "2026-09-01", "start_time": "13:00", "end_time": "14:30", "tutee_signed": "yes", "notes": "Lists"}


class PipelineTestCase(AppTestCase):
    def setUp(self):
        super().setUp()
        self.out = Path(tempfile.mkdtemp(dir=self.tmp))
        self.csv_path = Path(self.tmp) / "logs.csv"

    def write_csv(self, rows, columns=EXPECTED_COLUMNS):
        with open(self.csv_path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)

    def context(self):
        return PipelineContext(conn=self.conn, csv_path=self.csv_path, processed_dir=self.out)

    def row(self, number=2, **changes):
        data = dict(GOOD, _row=number)
        data.update(changes)
        return data


class StageBaseTests(PipelineTestCase):
    def test_process_must_be_overridden(self):
        with self.assertRaises(NotImplementedError):
            PipelineStage(self.context()).process([])

    def test_run_records_time_and_counts_even_when_a_stage_fails(self):
        class Broken(PipelineStage):
            name = "Broken"

            def process(self, records):
                raise PipelineError("boom")

        stage = Broken(self.context())
        with self.assertRaises(PipelineError):
            stage.run([1, 2])
        self.assertEqual((stage.result.status, stage.result.records_in), ("failed", 2))
        self.assertGreaterEqual(stage.result.duration_ms, 0)


class AcquireTests(PipelineTestCase):
    def test_reads_rows_with_their_spreadsheet_row_numbers(self):
        self.write_csv([GOOD, GOOD])
        rows = AcquireStage(self.context()).run([])
        self.assertEqual([r["_row"] for r in rows], [2, 3])

    def test_missing_file_fails_the_stage(self):
        with self.assertRaises(PipelineError):
            AcquireStage(self.context()).run([])

    def test_missing_column_fails_the_stage(self):
        self.write_csv([GOOD], columns=[c for c in EXPECTED_COLUMNS if c != "end_time"])
        with self.assertRaisesRegex(PipelineError, "end_time"):
            AcquireStage(self.context()).run([])

    def test_header_only_file_gives_zero_rows(self):  # boundary
        self.write_csv([])
        self.assertEqual(AcquireStage(self.context()).run([]), [])

    def test_loads_holidays_and_notes_the_fallback(self):
        self.write_csv([GOOD])
        context = self.context()
        stage = AcquireStage(context)
        stage.run([])
        self.assertEqual(context.holidays["2026-12-25"], "Christmas Day")
        self.assertEqual(context.holiday_source, "fallback")  # the API is "down" in tests
        self.assertIn("unavailable", stage.result.message)


class ValidateTests(PipelineTestCase):
    def validate(self, *rows):
        context = self.context()
        context.holidays = {"2026-11-30": "Bonifacio Day"}
        stage = ValidateStage(context)
        return stage.run(list(rows)), context.rejections

    def test_good_row_passes(self):
        kept, rejected = self.validate(self.row())
        self.assertEqual((len(kept), rejected), (1, []))

    def test_a_person_cannot_log_hours_tutoring_themselves(self):
        # Tina is a tutor who also gets help; she still can't be on both sides of one session.
        self.conn.execute("INSERT INTO user_roles (user_id, role) VALUES (?, 'tutee')", (self.tutor,))
        kept, rejected = self.validate(self.row(tutee_email="tina@test.example"))
        self.assertEqual(kept, [])
        self.assertIn("same person", rejected[0][2])

    def test_each_bad_row_is_rejected_with_a_reason(self):
        cases = {
            "no tutor account": self.row(tutor_email="ghost@test.example"),
            "no tutee account": self.row(tutee_email="tina@test.example"),  # a tutor, not a tutee
            "unknown subject": self.row(subject_code="XX999"),
            "not a real date": self.row(session_date="2026-02-30"),
            "in the future": self.row(session_date="2999-01-04"),
            "sunday": self.row(session_date="2026-10-18"),
            "holiday": self.row(session_date="2026-11-30"),
            "not valid": self.row(start_time="25:00"),
            "not after the start": self.row(end_time="12:00"),
            "did not sign": self.row(tutee_signed="no"),
            "is empty": self.row(notes="x", tutor_email="  "),
            "not an e-mail": self.row(tutor_email="tina at test"),
        }
        for reason, row in cases.items():
            kept, rejected = self.validate(row)
            self.assertEqual(kept, [], reason)
            self.assertIn(reason, rejected[0][2].lower(), reason)

    def test_session_length_boundaries(self):
        kept, rejected = self.validate(
            self.row(2, start_time="13:00", end_time="13:15"),  # 15 min: shortest allowed
            self.row(3, start_time="08:00", end_time="12:00"),  # 240 min: longest allowed
            self.row(4, start_time="13:00", end_time="13:14"),  # 14 min: too short
            self.row(5, start_time="08:00", end_time="12:01"),  # 241 min: too long
        )
        self.assertEqual([r["_row"] for r in kept], [2, 3])
        self.assertEqual([n for n, _s, _r in rejected], [4, 5])

    def test_one_bad_row_does_not_stop_the_others(self):
        kept, rejected = self.validate(self.row(2), self.row(3, subject_code="NOPE"), self.row(4))
        self.assertEqual(len(kept), 2)
        self.assertEqual(rejected[0][0], 3)


class CleanTests(PipelineTestCase):
    def test_normalises_values(self):
        messy = self.row(tutor_email="  Tina@Test.Example ", subject_code="cc 103", start_time="8:00", end_time="9:00", notes=" hi​ ")
        cleaned = CleanStage(self.context()).run([messy])[0]
        self.assertEqual(cleaned["tutor_email"], "tina@test.example")
        self.assertEqual(cleaned["subject_code"], "CC103")
        self.assertEqual((cleaned["start_minute"], cleaned["end_minute"]), (480, 540))
        self.assertEqual(cleaned["notes"], "hi")

    def test_duplicates_are_rejected_and_point_to_the_first_copy(self):
        context = self.context()
        kept = CleanStage(context).run([self.row(2), self.row(3, tutor_email="TINA@test.example")])
        self.assertEqual(len(kept), 1)
        self.assertEqual(context.rejections, [(3, "Clean", "duplicate of row 2 (same tutor, tutee, date and start)")])

    def test_same_people_at_a_different_time_is_not_a_duplicate(self):  # boundary
        kept = CleanStage(self.context()).run([self.row(2), self.row(3, start_time="14:30", end_time="15:00")])
        self.assertEqual(len(kept), 2)


class ProcessStoreServeTests(PipelineTestCase):
    def cleaned(self, *rows):
        return CleanStage(self.context()).run(list(rows))

    def test_process_computes_minutes_and_totals(self):
        context = self.context()
        processed = ProcessStage(context).run(self.cleaned(self.row(2), self.row(3, start_time="15:00", end_time="15:45")))
        self.assertEqual([p["minutes"] for p in processed], [90, 45])
        self.assertEqual(context.totals, {self.tutor: 135})
        self.assertTrue(processed[0]["import_key"].startswith("paper:tina@test.example:"))

    def test_process_with_no_rows(self):  # boundary
        context = self.context()
        self.assertEqual(ProcessStage(context).run([]), [])
        self.assertEqual(context.totals, {})

    def test_store_inserts_counted_paper_hours_and_skips_repeats(self):
        processed = ProcessStage(self.context()).run(self.cleaned(self.row()))
        first = StoreStage(self.context()).run(processed)
        second = StoreStage(self.context()).run(processed)
        self.assertEqual((len(first), len(second)), (1, 0))
        log = self.conn.execute("SELECT minutes, source, counted FROM session_logs").fetchall()
        self.assertEqual([tuple(r) for r in log], [(90, "paper", 1)])
        self.assertTrue((self.out / "clean_session_logs.csv").exists())
        self.assertTrue((self.out / "rejected_rows.csv").exists())

    def test_serve_writes_the_hours_report(self):
        processed = ProcessStage(self.context()).run(self.cleaned(self.row()))
        StoreStage(self.context()).run(processed)
        report = ServeStage(self.context()).run(processed)
        tina = next(item for item in report if item["tutor_id"] == self.tutor)
        self.assertEqual(tina["minutes"], 90)
        saved = json.loads((self.out / "hours_report.json").read_text())
        self.assertEqual(len(saved["tutors"]), 2)


class FullRunTests(PipelineTestCase):
    def test_full_run_logs_every_stage_and_rejection(self):
        self.write_csv([GOOD, dict(GOOD, subject_code="BAD1"), GOOD])
        run = run_pipeline(self.conn, self.csv_path, self.out)
        self.assertEqual(run["status"], "done")
        self.assertEqual((run["records_in"], run["records_out"], run["rejected"]), (3, 1, 2))
        self.assertEqual([s["name"] for s in run["stages"]], ["Acquire", "Validate", "Clean", "Process", "Store", "Serve"])
        self.assertTrue(all(s["status"] == "done" for s in run["stages"]))
        saved = last_run(self.conn)
        self.assertEqual(len(saved["stages"]), 6)
        self.assertEqual([r["row_number"] for r in saved["rejections"]], [3, 4])
        self.assertTrue(os.path.exists(self.out / "run_log.json"))

    def test_failed_stage_marks_later_stages_skipped(self):
        run = run_pipeline(self.conn, self.csv_path, self.out)  # the CSV doesn't exist
        self.assertEqual(run["status"], "failed")
        self.assertEqual([s["status"] for s in run["stages"]], ["failed"] + ["skipped"] * 5)
        self.assertIn("not found", run["message"])

    def test_running_twice_never_counts_hours_twice(self):
        self.write_csv([GOOD])
        run_pipeline(self.conn, self.csv_path, self.out)
        second = run_pipeline(self.conn, self.csv_path, self.out)
        self.assertEqual(second["records_out"], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM session_logs").fetchone()[0], 1)

    def test_the_real_sample_file_imports(self):
        # Matches the seed's accounts, so use the seed itself here.
        from scripts.seed import seed

        seed(self.conn, run_import=False)
        run = run_pipeline(self.conn, processed_dir=self.out)
        self.assertEqual(run["status"], "done")
        self.assertGreaterEqual(run["records_in"], 20)
        self.assertEqual(run["rejected"], 11)

    def test_pipeline_endpoints(self):
        self.assertError(self.client.get("/api/pipeline/runs/latest"), 404)
        self.login_as("tutee")
        self.assertError(self.client.post("/api/pipeline/runs"), 403)
        self.login_as("coordinator")
        response = self.client.post("/api/pipeline/runs")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(len(response.get_json()["run"]["stages"]), 6)
        self.assertEqual(self.client.get("/api/pipeline/runs/latest").status_code, 200)
        self.assertEqual(self.client.get("/pipeline").status_code, 200)
