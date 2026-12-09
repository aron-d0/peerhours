# Processing pipeline

Tutors' service hours used to be written in a paper logbook. The
pipeline imports the typed-up logbook pages and turns them into counted
service hours, refusing bad rows with a reason.

```bash
python -m pipeline.run                    # data/raw/paper_session_logs.csv
python -m pipeline.run --csv other.csv
```

Coordinators can also run it from the **Pipeline** page (`/pipeline`), which
shows the last run: each stage's status, records in and out, run time, and
every rejected row with its reason.

```mermaid
flowchart LR
    RAW[(data/raw/<br>paper_session_logs.csv)] --> A
    API{{Nager.Date API<br>PH holidays}} --> A
    A[1 Acquire<br>AcquireStage] --> V[2 Validate<br>ValidateStage]
    V --> C[3 Clean<br>CleanStage]
    C --> P[4 Process<br>ProcessStage]
    P --> S[5 Store<br>StoreStage]
    S --> SV[6 Serve<br>ServeStage]
    V -. RowRejected + reason .-> R[(pipeline_rejections<br>rejected_rows.csv)]
    C -. duplicate rows .-> R
    S --> DB[(SQLite<br>session_logs)]
    S --> OUT[(data/processed/<br>clean_session_logs.csv)]
    SV --> REP[(hours_report.json)]
    SV --> UI[Dashboards and<br>Pipeline page]
```

| # | Stage | File / class | Input | Output | Rejects |
| --- | --- | --- | --- | --- | --- |
| 1 | Acquire | `pipeline/acquire.py` `AcquireStage` | the CSV file; holidays for each year in it (Nager.Date, fixed-date fallback) | list of row dicts, each with its spreadsheet row number | stops the run if the file or a column is missing |
| 2 | Validate | `pipeline/validate.py` `ValidateStage` | raw rows | rows that pass every check | unknown tutor/tutee/subject, bad or future date, Sunday, holiday, bad time, end before start, length outside 15–240 min, not signed, tutor and tutee the same person |
| 3 | Clean | `pipeline/clean.py` `CleanStage` | valid rows | trimmed, lower-case e-mails, upper-case codes, times as minutes | duplicates (a `set` of tutor + tutee + date + start) |
| 4 | Process | `pipeline/process.py` `ProcessStage` | clean rows | records with minutes, user and subject IDs, an import key; totals per tutor | none |
| 5 | Store | `pipeline/store.py` `StoreStage` | records | rows newly inserted into `session_logs` (source `paper`, counted); `clean_session_logs.csv`, `rejected_rows.csv` | already-imported rows are skipped, never counted twice |
| 6 | Serve | `pipeline/serve.py` `ServeStage` | stored records | `hours_report.json`, the hours each dashboard shows | none |

Every stage inherits `PipelineStage.run()` (`pipeline/stage.py`), which
times the stage, counts records in and out, and records the status in a
`try / except / else / finally`. Validate and Clean inherit from
`RowCheckingStage`, which catches each `RowRejected` and moves on, so one
bad row never stops the run. `pipeline/run.py` saves the run to the
`pipeline_runs`, `pipeline_stage_runs` and `pipeline_rejections` tables
and to `data/processed/run_log.json`.

The sample file has 33 rows: 22 import and 11 are rejected on purpose
(one of each kind of mistake), so a run shows every rule working.
