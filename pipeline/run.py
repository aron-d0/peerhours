"""Run the processing pipeline from start to finish.

    python -m pipeline.run                      # the default CSV in data/raw/
    python -m pipeline.run --csv other.csv

Acquire -> Validate -> Clean -> Process -> Store -> Serve. Each stage gets
the previous stage's output. The run, every stage's numbers and every
rejected row are saved to the database (the Pipeline page reads them)
and to data/processed/run_log.json.
"""

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

from config import BASE_DIR, Config
from db import connect, init_schema, query_all, query_one, transaction
from errors import PipelineError
from pipeline.acquire import AcquireStage
from pipeline.clean import CleanStage
from pipeline.process import ProcessStage
from pipeline.serve import ServeStage
from pipeline.stage import PipelineContext
from pipeline.store import StoreStage
from pipeline.validate import ValidateStage

STAGES = (AcquireStage, ValidateStage, CleanStage, ProcessStage, StoreStage, ServeStage)
DEFAULT_CSV = BASE_DIR / "data" / "raw" / "paper_session_logs.csv"
PROCESSED_DIR = BASE_DIR / "data" / "processed"


def run_pipeline(conn, csv_path=DEFAULT_CSV, processed_dir=PROCESSED_DIR):
    """Run every stage in order and save the run log. Returns the run as a dict."""
    context = PipelineContext(conn=conn, csv_path=Path(csv_path), processed_dir=Path(processed_dir))
    stages = [stage_class(context) for stage_class in STAGES]
    started_at = datetime.now().isoformat(timespec="seconds")
    clock = time.perf_counter()

    records = []
    status, message = "done", ""
    for stage in stages:
        if status == "failed":
            stage.result.status = "skipped"  # a stage after a failure never ran
            continue
        try:
            records = stage.run(records)
        except PipelineError as error:
            status, message = "failed", f"{stage.name} failed: {error}"

    run = {
        "source_file": Path(csv_path).name,
        "status": status,
        "records_in": stages[0].result.records_out,
        "records_out": stages[4].result.records_out if status == "done" else 0,
        "rejected": len(context.rejections),
        "duration_ms": round((time.perf_counter() - clock) * 1000),
        "started_at": started_at,
        "message": message or f"Holidays from {'Nager.Date' if context.holiday_source == 'api' else 'the fixed-date fallback'}.",
        "stages": [vars(stage.result) | {"position": i, "description": stage.description} for i, stage in enumerate(stages, start=1)],
        "rejections": [{"row_number": n, "stage": s, "reason": r} for n, s, r in sorted(context.rejections)],
    }
    run["id"] = _save_run(conn, run)
    Path(processed_dir).mkdir(parents=True, exist_ok=True)
    (Path(processed_dir) / "run_log.json").write_text(json.dumps(run, indent=2, ensure_ascii=False), encoding="utf-8")
    return run


def _save_run(conn, run):
    with transaction(conn):
        cursor = conn.execute(
            """INSERT INTO pipeline_runs (source_file, status, records_in, records_out, rejected, duration_ms, started_at, message)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (run["source_file"], run["status"], run["records_in"], run["records_out"], run["rejected"],
             run["duration_ms"], run["started_at"], run["message"]),
        )
        run_id = cursor.lastrowid
        conn.executemany(
            """INSERT INTO pipeline_stage_runs (run_id, position, stage, status, records_in, records_out, errors, duration_ms, message)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [(run_id, s["position"], s["name"], s["status"], s["records_in"], s["records_out"], s["errors"], s["duration_ms"], s["message"])
             for s in run["stages"]],
        )
        conn.executemany(
            "INSERT INTO pipeline_rejections (run_id, row_number, stage, reason) VALUES (?, ?, ?, ?)",
            [(run_id, r["row_number"], r["stage"], r["reason"]) for r in run["rejections"]],
        )
    return run_id


def last_run(conn):
    """The most recent run with its stages and rejected rows, or None."""
    row = query_one(conn, "SELECT * FROM pipeline_runs ORDER BY id DESC LIMIT 1")
    if row is None:
        return None
    run = dict(row)
    descriptions = {stage_class.name: stage_class.description for stage_class in STAGES}
    run["stages"] = [
        dict(stage) | {"description": descriptions.get(stage["stage"], "")}
        for stage in query_all(conn, "SELECT * FROM pipeline_stage_runs WHERE run_id = ? ORDER BY position", (row["id"],))
    ]
    run["rejections"] = [
        dict(item) for item in query_all(conn, "SELECT row_number, stage, reason FROM pipeline_rejections WHERE run_id = ? ORDER BY row_number", (row["id"],))
    ]
    return run


def _print_run(run):
    print(f"\nPipeline run #{run['id']}  ({run['source_file']})  status: {run['status'].upper()}")
    print(f"{'#':<3}{'Stage':<10}{'Status':<9}{'In':>5}{'Out':>6}{'Errors':>8}{'ms':>7}  Note")
    for stage in run["stages"]:
        print(f"{stage['position']:<3}{stage['name']:<10}{stage['status']:<9}{stage['records_in']:>5}{stage['records_out']:>6}"
              f"{stage['errors']:>8}{stage['duration_ms']:>7}  {stage['message']}")
    if run["rejections"]:
        print(f"\nRejected rows ({len(run['rejections'])}):")
        for item in run["rejections"]:
            print(f"  row {item['row_number']:>3} [{item['stage']}] {item['reason']}")
    print(f"\n{run['records_in']} rows in, {run['records_out']} stored, {run['rejected']} rejected, {run['duration_ms']} ms. {run['message']}")
    print("Files: data/processed/run_log.json, clean_session_logs.csv, rejected_rows.csv, hours_report.json\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Import paper session logs into PeerHours.")
    parser.add_argument("--csv", default=str(DEFAULT_CSV), help="CSV file to import (default: data/raw/paper_session_logs.csv)")
    parser.add_argument("--db", default=Config.DATABASE_PATH, help="SQLite database file")
    args = parser.parse_args(argv)

    conn = connect(args.db)
    try:
        init_schema(conn)
        run = run_pipeline(conn, args.csv)
        _print_run(run)
        return 0 if run["status"] == "done" else 1
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
