# PeerHours

**Peer tutoring matching and service-hours log.** Students who need help find a peer tutor by subject and free time; tutors' service hours are logged, confirmed by the tutee, and counted toward certificates, replacing the paper logbook.

**Live:** https://peerhours-production.up.railway.app

| Page | Link |
| --- | --- |
| Architecture | [/architecture](https://peerhours-production.up.railway.app/architecture) |
| Processing pipeline (last run) | [/pipeline](https://peerhours-production.up.railway.app/pipeline) |
| AI slop vs. engineered | [/compare](https://peerhours-production.up.railway.app/compare) |

Case study CS-06, Peer Tutoring Matching and Hours Log · Python 3 · Flask · SQLite.

---

## 2. Problem, objectives and users

**Problem.** Students who need help and students willing to tutor cannot find each other, and tutors' service hours are recorded on paper. A paper logbook can't show who is free when, gets lost or filled in late, and lets a tutor write any number of hours with no one confirming them.

**Objectives**

1. Match a tutee with a peer tutor by **subject** and **schedule**, ranked so the best fit is first and no tutor is double-booked.
2. Keep an honest **session log**: hours count only after the tutee (or a coordinator) confirms them.
3. Give the student services office a **service-hours summary and certificate list**: every tutor with confirmed hours gets a printable certificate stating those hours.
4. Import last term's **paper logbook** through a processing pipeline that rejects bad rows with a reason.
5. Never book a session on a **Philippine public holiday** (Nager.Date API) or a Sunday.

**Intended users**

| Role | What they do |
| --- | --- |
| Tutee | Asks for help, picks a ranked tutor, edits or deletes a request while it's waiting, confirms or disputes logged hours. |
| Peer tutor | Sets subjects and weekly free times, accepts or declines requests, logs session minutes, watches hours toward a certificate. |
| *Both* | A student can be a tutee **and** a tutor on one account: "Also tutor" (or "Also get help") adds the other role, and a Tutee / Tutor switch in the header changes which one they're using. |
| Student services coordinator | Sees every tutor's hours, prints certificates, resolves disputes, manages subjects and accounts (edit details, set a new password, deactivate), imports paper logs, reads the notice outbox. |

**Assumptions the case left open.** The case card names the features but not these numbers, so we chose realistic values. Each is one setting in the file shown, for a school to change.

| Value | Where it is set |
| --- | --- |
| Campus hours: Monday to Saturday, 7:00 AM–7:00 PM (no Sundays; no holidays, from Nager.Date, as the case says) | `models/request.py` → `CAMPUS_OPEN`, `CAMPUS_CLOSE` |
| Session length: 30 minutes to 3 hours, in 15-minute steps | `models/request.py` → `DURATION_MIN`, `DURATION_MAX`, `DURATION_STEP` |
| Sessions can be booked up to 60 days ahead | `models/request.py` → `BOOK_AHEAD_DAYS` |
| Match score: Subject 50 + Schedule 50 (minus 10 per step down a prerequisite chain) | `models/matching.py` → `SubjectRule`, `ScheduleRule` |
| Hours count once the tutee confirms them; the coordinator settles disputes | `models/request.py` → `STATUS_TRANSITIONS` |
| Paper-log rows accepted from 15 to 240 minutes | `pipeline/validate.py` → `MIN_MINUTES`, `MAX_MINUTES` |
| Certificate list: every tutor with confirmed hours; the certificate states them | `models/hours.py` → `HoursSummary.has_certificate` |
| Log-in limit: 8 failed tries per e-mail per 10 minutes | `services/users.py` → `MAX_FAILED_LOGINS` |

## 3. Features

| Feature | Screenshot |
| --- | --- |
| **Ranked matching** by subject (prerequisite chains included) and schedule, 50 points each; tutors who are already booked or not free are left out. | ![Tutee search with ranked tutor cards](docs/screenshots/tutee-matches.png) |
| **Tutee dashboard.** Upcoming sessions, hours to confirm, history; edit or delete a request while it's pending. | ![Tutee dashboard](docs/screenshots/tutee-dashboard.png) |
| **Tutor dashboard.** Requests to accept or decline, schedule, hours log, confirmed hours so far. | ![Tutor dashboard](docs/screenshots/tutor-dashboard.png) |
| **Tutor profile.** Subjects and weekly free-time blocks (overlaps and out-of-hours blocks refused). | ![Tutor profile editor](docs/screenshots/tutor-profile.png) |
| **Coordinator hours summary**: confirmed hours, sessions and hours waiting for confirmation per tutor. | ![Coordinator hours table](docs/screenshots/coordinator-hours.png) |
| **Certificate list**: every tutor with confirmed hours, each with a printable certificate. | ![Certificate list](docs/screenshots/coordinator-certificates.png) |
| **Match notices** (simulated e-mail) in the outbox. | ![Outbox](docs/screenshots/coordinator-outbox.png) |
| **Processing pipeline page**: every stage's status, records in/out, run time, rejected rows. | ![Pipeline page](docs/screenshots/pipeline.png) |
| **Holiday calendar** from Nager.Date on the home page; holidays block bookings. | ![Home page](docs/screenshots/home.png) |
| **Validation** with a message under each field. | ![Sign-up validation errors](docs/screenshots/validation-errors.png) |
| **One account, two roles.** A tutee who wants to tutor (or a tutor who needs help) adds the other role from their dashboard and switches in the header. They're never matched with themselves and can't be booked to give and get help at the same time; log-in lands on the role used last. | ![Tutor dashboard after adding the tutor role, with the Tutee / Tutor switch](docs/screenshots/two-roles.png) |
| **Phone and dark mode.** | ![Tutor dashboard on a phone in dark mode](docs/screenshots/phone-dark-tutor.png) |

Also: every conflict is shown where it happens (a time you or the tutor already have booked appears under Start and on the tutor's card; a taken e-mail or subject code under its field; refused actions under their button), a show/hide password (eye) button on every password box, light/dark toggle, themed confirm dialogs (never the browser's `confirm()`), loading spinners on every button, toasts, keyboard-operable tabs, character counters, an audit log of every change, and custom error pages.

## 4. Tech stack

| Layer | Choice | Why |
| --- | --- | --- |
| Language | Python 3.11+ (3.12 on Railway, tested on 3.14) | Course requirement |
| Web framework | Flask 3 | Routing, templates, sessions; small enough to read in full |
| Database | SQLite via the standard `sqlite3` module | No server to run; one file on a Railway volume |
| External API | Nager.Date via `requests` | Philippine public holidays, no key needed |
| Config | `python-dotenv` | Settings and secrets come from `.env`, never the code |
| Server | gunicorn | Production WSGI server on Railway |
| Frontend | Jinja templates, plain JavaScript, hand-written CSS | No build step; self-hosted fonts (Schibsted Grotesk, Source Sans 3, IBM Plex Mono) |
| Tests | `unittest` + `unittest.mock` | Standard library, as required |

**Installed modules** (`pip list`, matching `requirements.txt`, made with `pip freeze`):

| Module | Version | Used for |
| --- | --- | --- |
| Flask | 3.1.3 | the web app |
| Werkzeug | 3.1.9 | Flask's HTTP layer; password hashing (scrypt), ProxyFix |
| Jinja2 | 3.1.6 | HTML templates |
| MarkupSafe | 3.0.4 | auto-escaping in templates (stops HTML injection) |
| itsdangerous | 2.2.0 | signs the session cookie |
| click | 8.5.1 | the `flask` command |
| blinker | 1.9.0 | Flask signals (dependency) |
| requests | 2.34.2 | calling the Nager.Date API |
| urllib3, idna, certifi, charset-normalizer | 2.8.0, 3.21, 2026.11.20, 3.5.3 | dependencies of requests (HTTPS, certificates) |
| python-dotenv | 1.2.4 | loading `.env` |
| tzdata | 2026.6 | the Asia/Manila time zone, for computers that don't ship one (Windows) |
| gunicorn | 27.0.1 | production server |

## 5. System architecture

Full page: **[/architecture](https://peerhours-production.up.railway.app/architecture)** (source: [`docs/architecture.html`](docs/architecture.html)), with layers, connections, build/deploy steps, the pipeline, three numbered runtime flows, the legend and a not-built list.

```
Users (tutee · tutor · coordinator)
   │ HTTPS
Railway (gunicorn app:app) + volume /data
   │ same origin
Frontend: Jinja pages + plain JS (fetch → /api)
   │ JSON, session cookie
Backend: routes/ → services/ → models/ ; pipeline/
   │ sqlite3, ? placeholders, BEGIN IMMEDIATE
Data: SQLite (/data/peerhours.db) + data/raw, data/processed
   │ HTTPS from the server, 5 s timeout, 12 h cache
External: Nager.Date (live) · e-mail notices (simulated outbox)
```

```
peerhours/
├── app.py              create_app(): headers, error handlers, auto-seed; `app` for gunicorn
├── config.py           settings from environment variables
├── errors.py           custom exception tree
├── db/                 connect(), transaction(), schema.sql
├── models/             user.py, request.py (workflow), matching.py, subjects.py (recursion), hours.py
├── services/           requests_service, tutors, subjects, users, hours_service, holidays, validation, text, timeutil, audit
├── routes/             api.py (REST), pages.py, helpers.py (role checks)
├── pipeline/           stage.py, acquire, validate, clean, process, store, serve, run.py
├── scripts/            seed.py, create_coordinator.py
├── templates/  static/ pages, CSS, JS, fonts, images
├── data/raw/           paper_session_logs.csv (pipeline input)
├── data/processed/     pipeline output (rebuilt each run)
├── tests/              unittest suite
├── ai-slop/            the unreviewed AI version (never deployed)
└── docs/               architecture.html, pipeline.md, test results, screenshots
```

## 6. Processing pipeline

Imports the typed-up paper logbook (`data/raw/paper_session_logs.csv`, 33 rows) into counted service hours. Run it with `python -m pipeline.run`, or the **Run the pipeline now** button on [/pipeline](https://peerhours-production.up.railway.app/pipeline) (coordinators). Details: [`docs/pipeline.md`](docs/pipeline.md).

```mermaid
flowchart LR
    RAW[(data/raw/<br>paper_session_logs.csv)] --> A
    API{{Nager.Date API<br>PH holidays}} --> A
    A[1 Acquire] --> V[2 Validate]
    V --> C[3 Clean]
    C --> P[4 Process]
    P --> S[5 Store]
    S --> SV[6 Serve]
    V -. RowRejected + reason .-> R[(pipeline_rejections<br>rejected_rows.csv)]
    C -. duplicates .-> R
    S --> DB[(SQLite session_logs)]
    SV --> REP[(hours_report.json)]
    SV --> UI[Dashboards + Pipeline page]
```

| # | Stage | Input | Output |
| --- | --- | --- | --- |
| 1 | Acquire (`AcquireStage`) | CSV file; holidays for each year in it | row dicts with their spreadsheet row numbers |
| 2 | Validate (`ValidateStage`) | raw rows | rows passing every check; others rejected with a reason (unknown person or subject, bad/future date, Sunday, holiday, bad time, length outside 15–240 min, unsigned, tutor and tutee the same person) |
| 3 | Clean (`CleanStage`) | valid rows | normalised rows (e-mail case, codes, times as minutes); duplicates rejected using a `set` |
| 4 | Process (`ProcessStage`) | clean rows | records with minutes, IDs and an import key; totals per tutor |
| 5 | Store (`StoreStage`) | records | new `session_logs` rows (already-imported ones skipped); `clean_session_logs.csv`, `rejected_rows.csv` |
| 6 | Serve (`ServeStage`) | stored records | `hours_report.json`, the figures the dashboards show |

Each run is saved to `pipeline_runs`, `pipeline_stage_runs`, `pipeline_rejections` and `data/processed/run_log.json`. The sample file gives **33 in → 22 stored, 11 rejected**, one of each kind of mistake. Running it again stores 0, because hours are never imported twice.

## 7. Course topics map

| Topic | Where (file → function/class) |
| --- | --- |
| Variables and data types | `config.py` → `Config` (str, float, bool); `models/hours.py` → `HoursSummary.to_dict` (int, str, None, dict) |
| Comments | every module; e.g. `db/__init__.py` → `transaction` explains why `BEGIN IMMEDIATE` |
| Input | `scripts/create_coordinator.py` → `ask`, `main` (`input()`, `getpass`) |
| Arithmetic incl. `//`, `%`, `**` | `services/timeutil.py` → `format_time` (`//`, `%`); `models/hours.py` → `HoursSummary.hours`, `leftover_minutes`; `services/requests_service.py` → `read_session_fields` (`10**9`, the largest id accepted) |
| Strings and string methods | `services/text.py` → `clean_text`; `pipeline/clean.py` → `CleanStage.check_row` (`strip`, `lower`, `upper`, `replace`); f-strings in `services/requests_service.py` |
| if / elif / else | `services/requests_service.py` → `check_session_slot`; `services/timeutil.py` → `format_duration` |
| while / for, break / continue | `pipeline/stage.py` → `RowCheckingStage.process` (`for` + `continue`); `scripts/create_coordinator.py` → `main` (`while True` + `continue`/`break`); `services/users.py` → `_too_many_failures` (`while`); `scripts/seed.py` → `_seed_sessions` (`break`) |
| Lists | `services/tutors.py` → `list_tutors`; `models/matching.py` → `Matcher.rank` (sort with a key) |
| Tuples | `models/request.py` → `STATUS_TRANSITIONS` values; `models/matching.py` → `DEFAULT_RULES`; `models/matching.py` → `Score`, `MatchQuery` (named tuples) |
| Dictionaries | `models/request.py` → `STATUS_TRANSITIONS`, `ROLE_TRANSITIONS`, `STATUS_LABELS`; `models/subjects.py` → `covered_subjects` |
| Sets | `pipeline/clean.py` → duplicate check (`self._seen`); `services/validation.py` → `Form.id_list`; `pipeline/acquire.py` → years in the file; `models/user.py` → `permissions` (frozenset) |
| Functions | `services/timeutil.py` → `parse_time`, `overlaps`; `models/request.py` → `assert_transition` |
| Modules | packages `models/`, `services/`, `routes/`, `pipeline/`, `db/`, `scripts/`; standard modules `sqlite3`, `csv`, `json`, `re`, `datetime` |
| Exceptions: custom, try/except/else/finally | `errors.py` (tree of 12 classes); `pipeline/stage.py` → `PipelineStage.run` (try/except/else/finally); `db/__init__.py` → `transaction` (try/except/else); `services/holidays.py` → `fetch_holidays` |
| File I/O (read CSV/JSON, write reports/logs) | `pipeline/acquire.py` (read CSV); `pipeline/store.py` → `_write_files` (write CSV); `pipeline/serve.py` (write JSON report); `pipeline/run.py` → `run_pipeline` (write `run_log.json`); `db/__init__.py` → `init_schema` (read SQL) |
| Recursion (justified) | `models/subjects.py` → `prerequisite_chain`: prerequisite chains have no fixed length, so the code follows the data's shape. Base cases: no prerequisite, or a subject already visited (stops a mistaken A→B→A loop). |
| Classes, objects, constructors | `models/user.py` → `User.__init__`; `models/hours.py` → `HoursSummary`; `pipeline/stage.py` → `PipelineStage.__init__` |
| `_protected` and `__private` | `models/user.py` → `self._first_name`, `self.__password_hash` (only readable through `check_password`); `pipeline/stage.py` → `self.__started_at` |
| Inheritance | `User` → `Tutee`, `Tutor`, `Coordinator`; `MatchRule` → `SubjectRule`, `ScheduleRule`; `PipelineStage` → `RowCheckingStage` → `ValidateStage`, `CleanStage`; `ApiError` → `ValidationError` … |
| Polymorphism | `User.home_path()` / `describe()` / `role_to_add()` overridden per role, called without knowing the role (`routes/pages.py` → `app_home`); `Matcher.evaluate` calls `rule.score()` on each rule; `run_pipeline` calls `stage.run()` on each stage |
| Git / GitHub | this repository: feature commits with explanatory bodies, `dev` and `main` branches |

## 8. REST API

Base path `/api`. JSON in and out. Every error has one shape: `{"error": "message"}` (form errors add `"fields": {"field": "message"}`). Status codes: 200, 201 created, 204 deleted, 400 invalid input, 401 not logged in, 403 not allowed, 404 not found, 405 wrong method, 409 conflicts with saved data, 429 too many log-in tries, 500 server bug (details logged, never shown).

| Method | Path | Description | Request body | Sample response | Role |
| --- | --- | --- | --- | --- | --- |
| POST | `/api/auth/register` | Sign up (tutee or tutor) and log in | `{"full_name","email","password","role","program","year_level"}` | `201 {"user":{…},"redirect":"/tutee"}` | anyone |
| POST | `/api/auth/login` | Log in | `{"email","password"}` | `200 {"user":{…},"redirect":"/tutor"}` · `401 {"error":"That e-mail and password don't match an account."}` | anyone |
| POST | `/api/auth/logout` | Log out | none | `204` | anyone |
| GET | `/api/auth/me` | Current user | none | `200 {"user":{"id":1,"role":"tutee","roles":["tutee","tutor"],…}}` | logged in |
| POST | `/api/auth/me/roles` | Add the other student role to this account | `{"role":"tutor"}` | `201 {"user":{"role":"tutee","roles":["tutee","tutor"],…}}` · `409` already held · `403` coordinator | tutee, tutor |
| PUT | `/api/auth/me/role` | Switch the role you're using (also where the next log-in lands) | `{"role":"tutor"}` | `200 {"user":{…},"redirect":"/tutor"}` · `403` role not held | logged in |
| GET | `/api/subjects` | Subjects with prerequisite chain and tutor count | none | `200 {"subjects":[{"code":"CC103","chain":["CC102","CC101"],"tutor_count":4}]}` | anyone |
| GET | `/api/subjects/:id` | One subject | none | `200 {"subject":{…}}` | anyone |
| POST | `/api/subjects` | Add a subject | `{"code","title","prerequisite_id"}` | `201 {"subject":{…}}` · `409` duplicate code | coordinator |
| PUT | `/api/subjects/:id` | Edit a subject | `{"code","title","prerequisite_id"}` | `200 {"subject":{…}}` · `409` prerequisite loop | coordinator |
| DELETE | `/api/subjects/:id` | Delete an unused subject | none | `204` · `409` used by sessions | coordinator |
| GET | `/api/tutors?subject_id=` | Active tutors with subjects and free times | none | `200 {"tutors":[…]}` | logged in |
| GET | `/api/tutors/:id` | One tutor | none | `200 {"tutor":{…}}` | logged in |
| PUT | `/api/tutors/me` | Own subjects, free times, bio | `{"bio","subject_ids":[1,3],"availability":[{"weekday":0,"start":"13:00","end":"15:00"}]}` | `200 {"tutor":{…}}` | tutor |
| GET | `/api/matches?subject_id&session_date&start_time&duration_minutes` | Ranked tutors for a session | none | `200 {"matches":[{"tutor":{…},"score":90,"breakdown":[…]}],"count":3}` | tutee |
| GET | `/api/requests?status=` | Own requests (all for coordinators) | none | `200 {"requests":[…]}` | logged in |
| POST | `/api/requests` | Request a tutor | `{"tutor_id","subject_id","topic","session_date","start_time","duration_minutes"}` | `201 {"request":{"status":"pending",…}}` · `409` tutor already booked | tutee |
| GET | `/api/requests/:id` | One request | none | `200 {"request":{…}}` · `404` not yours | owner, coordinator |
| PUT | `/api/requests/:id` | Edit a pending request | any of the POST fields | `200 {"request":{…}}` · `409` already answered | tutee (owner) |
| DELETE | `/api/requests/:id` | Delete a pending request | none | `204` · `409` cancel it instead | tutee (owner) |
| PUT | `/api/requests/:id/status` | Accept, decline, cancel, no-show, confirm, dispute, void | `{"status":"scheduled","note":""}` | `200 {"request":{…}}` · `403` role can't · `409` workflow can't | by role (see `ROLE_TRANSITIONS`) |
| POST | `/api/requests/:id/log` | Log session minutes | `{"minutes":75,"notes":"…"}` | `201 {"request":{"status":"logged",…}}` | tutor (owner) |
| GET | `/api/hours` | Own hours summary + log (tutor) or all tutors (coordinator) | none | `200 {"summary":{"display":"21 h 30 min","sessions":18,…}}` | tutor, coordinator |
| GET | `/api/certificates` | Certificate list: tutors with confirmed hours | none | `200 {"tutors":[{"full_name":"…","display":"92 h 00 min","sessions":…}]}` | coordinator |
| GET | `/api/users?role=&q=` | Accounts and counts per role | none | `200 {"users":[…],"counts":{"tutee":25,…}}` | coordinator |
| PUT | `/api/users/:id` | Edit an account: name, e-mail, program, year, (de)activate, new password | `{"full_name","email","program","year_level","is_active","password"?,"password_confirm"?}` (blank password keeps the old one) | `200 {"user":{…}}` · `400` passwords differ · `409` e-mail taken | coordinator |
| GET | `/api/outbox` | Simulated e-mail notices | none | `200 {"messages":[…]}` | coordinator |
| GET | `/api/audit` | Recent audit log | none | `200 {"entries":[…]}` | coordinator |
| GET | `/api/pipeline/runs/latest` | Last pipeline run, stages, rejections | none | `200 {"run":{"records_in":33,"records_out":22,"rejected":11,"stages":[…]}}` | anyone |
| POST | `/api/pipeline/runs` | Run the pipeline now | none | `201 {"run":{…}}` | coordinator |
| GET | `/api/holidays?year=` | PH holidays (default: the next 12) | none | `200 {"source":"api","holidays":[{"date":"2026-12-25","name":"Araw ng Pasko"}]}` | anyone |
| GET | `/api/health` | Health check | none | `200 {"status":"ok"}` | anyone |

Every POST and PUT is validated (`services/validation.py` → `Form`) and gives per-field messages.

## 9. External APIs

| Service | Status | How it's used |
| --- | --- | --- |
| [Nager.Date](https://date.nager.at) `GET /api/v3/PublicHolidays/{year}/PH` | **Live** | Bookings on a holiday are refused ("Campus is closed on December 25 (Christmas Day)"); the pipeline rejects paper logs dated on holidays; the home page lists the next holidays. |
| E-mail for match notices | **Simulated** | Notices (new request, accepted, declined, hours to confirm, disputes, cancellations) are written to the `outbox` table and shown on the coordinator's Outbox tab. Real sending needs a verified sender domain. |
| Payments | **Not applicable** | Peer tutoring is free; the case lists no payments. |

How the holiday call is protected (`services/holidays.py`):

- Called only from the backend with `requests.get(url, timeout=5)` and `raise_for_status()`, inside `try/except requests.RequestException`; failures become a `HolidayServiceError`.
- Each year's list is **cached for 12 hours**. After a failure it waits 60 seconds before trying again, so every booking doesn't wait for a timeout while the API is down.
- If it fails and nothing is cached, it **falls back** to the fixed-date holidays and says so ("The holiday service is unavailable right now…"). The page shows a loading message while it loads and a friendly notice if it fails.
- No key is needed. The URL is the `HOLIDAY_API_URL` setting.
- **Note:** Nager.Date has announced its v3 endpoints end on **31 January 2027**. Changing the setting is enough to move to a new version.
- Tested with `unittest.mock.patch` on `requests.get`: success, cache, timeout, HTTP 503, connection error, bad JSON, no-retry window, fallback.

## 10. Installation and running

Requires Python 3.11 or newer and git.

```bash
git clone https://github.com/aron-d0/peerhours.git
cd peerhours
python3 -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip list                               # shows the installed modules (section 3)
cp .env.example .env                   # Windows: copy .env.example .env
python -m scripts.seed                 # sample data
python -m unittest discover -s tests -v
python app.py                          # or: flask --app app run --debug
```

Open **http://127.0.0.1:5000**. In a new terminal, run `source .venv/bin/activate` again before the other commands: it is what makes `python` and `pip` mean the project's own copies (on a Mac without it, `python` is "command not found" and Flask is missing). `python3 app.py` is the one exception: it switches to `.venv` by itself.

Other commands:

```bash
python -m pipeline.run                         # run the processing pipeline
python -m scripts.create_coordinator           # add a coordinator account (asks for details)
python -m unittest discover -s ai-slop -v      # contract tests: engineered vs. AI version
```

`python -m http.server` would only serve files as they are. It can't run Python per request, log anyone in or reach the database, which is why the app runs on Flask.

## 11. Environment variables

Copy `.env.example` to `.env`. `.env` is git-ignored; never commit it.

| Variable | Example | Purpose |
| --- | --- | --- |
| `SECRET_KEY` | 64 random hex characters | Signs the log-in cookie. Generate: `python -c "import secrets; print(secrets.token_hex(32))"` |
| `DATABASE_PATH` | `data/peerhours.db` (Railway: `/data/peerhours.db`) | SQLite file. On Railway it must be inside the volume. |
| `AUTO_SEED` | `true` | Load sample data on start-up when there are no users |
| `SESSION_COOKIE_SECURE` | `false` locally, `true` on Railway | Send the cookie over HTTPS only |
| `HOLIDAY_API_URL` | `https://date.nager.at/api/v3/PublicHolidays` | Holiday API base URL |
| `HOLIDAY_COUNTRY` | `PH` | Country code |
| `HOLIDAY_API_TIMEOUT` | `5` | Seconds before the holiday call gives up |

## 12. Database and sample data

SQLite, schema in [`db/schema.sql`](db/schema.sql). Times are minutes after midnight (13:30 → 810), so overlap checks are plain comparisons.

```mermaid
erDiagram
    users ||--|{ user_roles : "holds (tutee, tutor or both)"
    users ||--o{ tutor_subjects : "tutor teaches"
    subjects ||--o{ tutor_subjects : ""
    subjects ||--o| subjects : "prerequisite"
    users ||--o{ availability : "tutor free times"
    users ||--o{ requests : "tutee asks"
    users ||--o{ requests : "tutor answers"
    subjects ||--o{ requests : ""
    requests ||--o| session_logs : "hours"
    users ||--o{ session_logs : "tutor's hours"
    users ||--o{ audit_log : "actor"
    requests ||--o{ outbox : "notices"
    pipeline_runs ||--o{ pipeline_stage_runs : ""
    pipeline_runs ||--o{ pipeline_rejections : ""
```

**Load it:** `python -m scripts.seed` (safe to rerun; it rebuilds everything). The live site seeds itself on first start when the database is empty. All people are made up and every e-mail uses the reserved `@peerhours.test` domain. Passwords are hashed with scrypt.

| Role | Accounts |
| --- | --- |
| Tutee | 25 (a student can hold both student roles; the seed starts everyone with one) |
| Peer tutor | 22 |
| Coordinator | 20 |

| Table | Rows after seeding |
| --- | --- |
| users | 67 |
| user_roles | 67 |
| subjects | 26 |
| tutor_subjects | 55 |
| availability | 84 |
| requests | 58–79 (see below) |
| session_logs | 320–377, incl. 22 imported by the pipeline |
| pipeline_runs / stage_runs / rejections | 1 / 6 / 11 |
| audit_log, outbox | fill up as people use the system |

Sessions are laid out around the day the seed runs and never land on a Sunday or a holiday, so the exact number of requests and hour logs changes a little from day to day; seeding on the same day always gives the same data.

**Test log-ins** (sample accounts only):

| Role | Name (placeholder) | E-mail | Password |
| --- | --- | --- | --- |
| Tutee | Juan Dela Cruz | `tutee@peerhours.test` | `tutee1234` |
| Tutor | Maria Santos | `tutor@peerhours.test` | `tutor1234` |
| Coordinator | Pedro Reyes | `coordinator@peerhours.test` | `coord1234` |

The log-in page has a one-click button for each of these three.

Every other sample account uses the same password as its role (e.g. `mae.rivera@peerhours.test` / `tutor1234`).

## 13. Testing

```bash
python -m unittest discover -s tests -v 2> docs/test-results.txt
```

(`unittest` prints its results to stderr, hence `2>`.) **178 tests, all passing:** [`docs/test-results.txt`](docs/test-results.txt).

![Test run](docs/screenshots/test-results.png)

| File | Covers |
| --- | --- |
| `test_pipeline.py` | every stage: positive, negative and boundary (e.g. 15 and 240 minutes pass, 14 and 241 fail; header-only file); failed stage → later stages skipped; running twice never double-counts |
| `test_models.py` | User subclasses (overridden `home_path`/`describe`, inherited `check_password`, private hash); workflow table; each `MatchRule` (overridden `score`, inherited `describe`); recursion base cases; matching uses subject and schedule only; certificate from one confirmed minute |
| `test_utils_and_exceptions.py` | `assertRaises` for **every** custom exception; time parsing, text cleaning, `Form` |
| `test_holidays.py` | Nager.Date with `mock.patch`: success, cache, timeout, HTTP error, connection error, bad JSON, retry pause, fallback; booking on a holiday refused |
| `test_api_auth_security.py` | sign-up, log-in, throttle, roles, pages; security headers, JSON 404/405/500, bad JSON, cross-site writes refused |
| `test_api_requests.py` | the full workflow over HTTP; double booking, back-to-back, past/Sunday/too-far dates, campus hours, lengths; edit/delete; log-hours rules |
| `test_transition_sweep.py` | **every** status change × every role through the real route (192 combinations) |
| `test_api_roles.py` | one account as tutee and tutor: add a role, switch, log-in lands on the last role, refused cases (coordinator, unheld or duplicate role); never matched with yourself; no getting help while tutoring and no accepting while getting help; old databases get their roles |
| `test_api_admin.py` | subjects CRUD and loop check, users (editing details, new password logs the person out everywhere, mismatched or taken values refused), hours and certificates, tutor profile rules; the seed meets the 20-per-role / 20-per-table rule with no double bookings |

The same 10 contract tests also run against the AI version: `python -m unittest discover -s ai-slop -v` ([`docs/test-results-slop.txt`](docs/test-results-slop.txt)).

## 14. Deployment

**Host:** Railway, project `peerhours`, service `peerhours`, deployed from `main` of this repository.

| Setting | Value |
| --- | --- |
| Build | `pip install -r requirements.txt` (Railway detects Python; `.python-version` = 3.12) |
| Start | `gunicorn app:app --bind 0.0.0.0:$PORT --workers 2 --timeout 60 --preload` (`Procfile`) |
| Volume | `peerhours-volume` mounted at `/data`; `DATABASE_PATH=/data/peerhours.db` |
| Variables | every variable in `.env.example`, with `SESSION_COOKIE_SECURE=true` and a fresh `SECRET_KEY` |
| Domain | https://peerhours-production.up.railway.app |

On first start the empty database is seeded automatically. `--preload` makes this happen once, before the two workers start. Afterwards the whole user test (sign-up, matching, request, edit, delete, accept, coordinator views, pipeline run) was run in a real browser against the live URL.

**Free-tier limits we ran into:** Railway's free plan gives $1 of usage a month and the service **sleeps when idle**. The first visit after a quiet period takes several seconds while it wakes. Open the site a few minutes before presenting. Data survives sleeps and redeploys because SQLite lives on the volume, not in the container.

## 15. AI slop vs. engineered

`ai-slop/` holds what an AI tool produced from **one short prompt**, *"Make a peer tutoring matching system with Flask"*, accepted without changes. It is **never deployed**. Side by side at **[/compare](https://peerhours-production.up.railway.app/compare)**.

| | AI slop | PeerHours |
| --- | --- | --- |
| Desktop | ![AI version, desktop](static/img/compare/slop-desktop.png) | ![PeerHours, desktop](static/img/compare/engineered-desktop.png) |
| Phone | ![AI version, phone](static/img/compare/slop-phone.png) | ![PeerHours, phone](static/img/compare/engineered-phone.png) |

| Area | AI slop | Engineered |
| --- | --- | --- |
| Code structure | one 90-line file, global lists | packages by job: routes, services, models, pipeline, db |
| Readability | emoji comments that repeat the code | named rules (`STATUS_TRANSITIONS`, `ROLE_TRANSITIONS`); comments say why |
| Validation | none | `Form` on every POST/PUT; calendar, hours, length rules |
| Error handling | `200 {"success": false}`; raw exception text | custom exceptions → correct codes; one `{"error"}` format |
| Security | no log-in, hard-coded secret, `debug=True` | hashed passwords, roles, ownership, CSP, throttle, `.env` |
| Accessibility | unlabeled inputs, emoji content, low contrast | labels, keyboard tabs, focus rings, live regions |
| Responsiveness | `min-width: 1200px` | fluid, one column on phones |
| Performance | data lost on restart; linear scans | indexed SQLite; cached API with timeout |
| Tests | none; **1/10** contract tests pass | 178 unit tests; **10/10** contract tests pass |
| Documentation | none | this README, architecture page, pipeline docs |

What the tests catch in the AI version: double bookings, past dates, Sundays, missing fields, 1000-minute sessions, hours counting with no tutee confirmation, anonymous booking, deleting other people's bookings, and the wrong error format. Details in [`ai-slop/README.md`](ai-slop/README.md).

## 16. AI usage disclosure

| Tool | Used for | How it was checked |
| --- | --- | --- |
| Claude (Anthropic) | Generating the `ai-slop/` version from one prompt (kept unedited on purpose); help drafting code, tests and documentation for the engineered version | Every feature was run and tested: the unittest suite, the contract tests, and a full browser run of the user test locally and on the live site. The group reviewed the code and can explain each part. |

## 17. Contributors

| Member | Role |
| --- | --- |
| Aron Jay Nicanor Dominguez (leader) | Backend, request workflow, deployment |
| Mariphil Ang Marigmen | External API, tutee pages |
| Michael Parlero Esguerra | Processing pipeline, tests |
