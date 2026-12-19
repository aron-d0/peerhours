# PeerHours

**Peer tutoring matching and service-hours log.** Students who need help find a peer tutor by subject and free time; tutors' service hours are logged, confirmed by the tutee, and counted toward certificates, replacing the paper logbook.

**Live:** https://peerhours.up.railway.app

| Page | Link |
| --- | --- |
| Architecture | [/architecture](https://peerhours.up.railway.app/architecture) |
| Processing pipeline (last run) | [/pipeline](https://peerhours.up.railway.app/pipeline) |
| AI slop vs. engineered | [/compare](https://peerhours.up.railway.app/compare) |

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
6. Show everyone one **general calendar** of holidays, tutors' free times and their own sessions.
7. Charge a **simple, fair price** (one hourly rate) and take payment online before the session, with refunds when a paid session is cancelled.

**Intended users**

| Role | What they do |
| --- | --- |
| Tutee | Asks for help (or picks a free time on the calendar), picks a ranked tutor, edits or deletes a request while it's waiting, pays once the tutor accepts, confirms or disputes logged hours. |
| Peer tutor | Sets subjects and weekly free times, accepts or declines requests, logs session minutes, watches hours toward a certificate. |
| *Both* | A student can be a tutee **and** a tutor on one account: "Also tutor" (or "Also get help") adds the other role, and a Tutee / Tutor switch in the header changes which one they're using. |
| Student services coordinator | Sees every tutor's hours, prints certificates, resolves disputes, sets the hourly rate, sends refunds, manages subjects and accounts (edit details, set a new password, deactivate), imports paper logs, reads the notice outbox. |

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
| Price: ₱150 an hour, charged for the session's length and rounded to the peso (30 min ₱75, 45 min ₱113, 2 h ₱300). Student peer tutors here usually charge ₱100–300 an hour. The coordinator can change it (₱50–1,000); a session keeps the price it was requested at. | `services/pricing.py` → `DEFAULT_HOURLY_RATE`; Payments tab |
| The tutee pays after the tutor accepts; the tutor can log hours only for a paid session; a paid session that is cancelled is owed back (a no-show isn't) | `services/payments.py` |

## 3. Features

| Feature | Screenshot |
| --- | --- |
| **General calendar** (`/calendar`), laid out like a desk calendar app. The week view has an hour grid with holidays in the all-day row, tutors' free times shaded by how many tutors are free, your own sessions on top, and a line for the current time. The month view shows holidays, sessions and how many tutors are free each day. Filter by subject or tutor. Clicking a free time lists who is free until when; a tutee's **Request** button opens the request form already filled in. Booked times, Sundays, holidays and the past are never offered. | ![Calendar, week view](docs/screenshots/calendar-week.png) ![Calendar, month view](docs/screenshots/calendar-month.png) |
| **Payment.** Price shown while you choose the length. After the tutor accepts, **Pay ₱150** opens Xendit's test-mode checkout (GCash, Maya, QR Ph, cards), or a clearly labelled simulated checkout when no Xendit key is set. Back on PeerHours the server asks Xendit whether it was paid. The coordinator's **Payments** tab shows this month's takings, refunds to send and the hourly rate. | ![Simulated checkout](docs/screenshots/pay.png) ![Coordinator payments tab](docs/screenshots/coordinator-payments.png) |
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
| External APIs | Nager.Date and Xendit via `requests` | Philippine public holidays (no key); payments in test mode (secret key from `.env`) |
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
| requests | 2.34.2 | calling the Nager.Date and Xendit APIs |
| urllib3, idna, certifi, charset-normalizer | 2.8.0, 3.21, 2026.11.20, 3.5.3 | dependencies of requests (HTTPS, certificates) |
| python-dotenv | 1.2.4 | loading `.env` |
| tzdata | 2026.6 | the Asia/Manila time zone, for computers that don't ship one (Windows) |
| gunicorn | 27.0.1 | production server |

## 5. System architecture

Full page: **[/architecture](https://peerhours.up.railway.app/architecture)** (source: [`docs/architecture.html`](docs/architecture.html)), with layers, connections, build/deploy steps, the pipeline, five numbered runtime flows, the legend and a not-built list.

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
External: Nager.Date (live) · Xendit payments (test mode, or simulated) · e-mail notices (simulated outbox)
```

```
peerhours/
├── app.py              create_app(): headers, error handlers, auto-seed; `app` for gunicorn
├── config.py           settings from environment variables
├── errors.py           custom exception tree
├── db/                 connect(), transaction(), schema.sql
├── models/             user.py, request.py (workflow), matching.py, subjects.py (recursion), hours.py
├── services/           requests_service, calendar, pricing, payments, xendit, tutors, subjects, users, hours_service, holidays, validation, text, timeutil, audit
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

Imports the typed-up paper logbook (`data/raw/paper_session_logs.csv`, 33 rows) into counted service hours. Run it with `python -m pipeline.run`, or the **Run the pipeline now** button on [/pipeline](https://peerhours.up.railway.app/pipeline) (coordinators). Details: [`docs/pipeline.md`](docs/pipeline.md).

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
| GET | `/api/calendar?view=week&from=&to=&subject_id=&tutor_id=` | Calendar: days (holiday, closed reason, free-tutor count), 30-minute free slots with who is free until when (week view only), your sessions | none | `200 {"days":[{"date":"2026-12-25","holiday":"Araw ng Pasko","closed":"Closed: Araw ng Pasko"}],"slots":[{"date":"2026-12-21","label":"1:00 PM","tutors":[{"full_name":"…","free_until_label":"4:00 PM"}]}],"sessions":[…]}` · `400` range over 7 (week) or 42 (month) days | logged in |
| GET | `/api/rate` | The hourly rate | none | `200 {"hourly_rate":150,"label":"₱150 an hour"}` | logged in |
| PUT | `/api/rate` | Change the hourly rate (new requests only) | `{"hourly_rate":180}` | `200 {…}` · `400` outside ₱50–1,000 | coordinator |
| POST | `/api/requests/:id/payments` | Open a checkout for a scheduled, unpaid session (amount is the saved price, never from the browser) | none | `201 {"payment_id":7,"amount":150,"mode":"xendit","checkout_url":"https://checkout-staging.xendit.co/…"}` · `409` not accepted yet or already paid | tutee (owner) |
| POST | `/api/payments/:id/sync` | Ask Xendit whether it was paid (on return from the checkout) | none | `200 {"payment":{"status":"paid","channel":"GCASH",…}}` | tutee (owner), coordinator |
| POST | `/api/payments/:id/simulate` | The simulated checkout's buttons (off while Xendit is set up) | `{"outcome":"paid"}` or `"failed"` | `200 {"payment":{"status":"paid",…}}` · `404` when Xendit is on | tutee (owner) |
| GET | `/api/payments` | This month's takings, refunds to send, latest 25 payments | none | `200 {"collected_label":"₱3,075","refunds":[…],"recent":[…]}` | coordinator |
| PUT | `/api/payments/:id/refunded` | Mark a refund as sent (the tutee gets a notice) | none | `200 {"payment":{"status":"refunded",…}}` · `409` not owed | coordinator |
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
| [Xendit](https://xendit.co) `POST /v2/invoices`, `GET /v2/invoices/{id}` | **Test mode** (no real money) when `XENDIT_SECRET_KEY` is set; otherwise a **simulated** checkout | The tutee pays for an accepted session on Xendit's own checkout page, so card and e-wallet details never reach PeerHours. On the way back the server asks Xendit for the invoice and trusts only that answer (and only if the amount matches). No webhook is used: the Xendit account's one webhook address belongs to another app, and asking on return works even on `localhost`. Calls have a 10-second timeout; a failure is a `502` with a plain message and the attempt is marked failed. |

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
| `XENDIT_SECRET_KEY` | blank, or a `xnd_development_…` test key | Payments through Xendit's test mode. Blank = simulated checkout. Never commit a key. |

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
    requests ||--o{ payments : "paid for by"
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
| payments | 45–55: every session past "scheduled" is paid, most upcoming scheduled ones, a few refunds; the demo tutee has one accepted session left to pay |
| settings | 0 until the coordinator changes the rate (₱150 an hour by default) |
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

All tests use the standard library's `unittest` (with `unittest.mock` for Nager.Date and Xendit), each on its own temporary database, so they never touch the real data or call a real API.

**How to run them** (from the project folder, with `.venv` activated):

```bash
python -m unittest discover -s tests -v                            # run and read the results on screen
python -m unittest discover -s tests -v 2> docs/test-results.txt   # save the results to a file
python -m unittest tests.test_payments -v                          # just one file
```

(`unittest` prints its results to stderr, hence `2>`.)

**Results: 224 tests, all passing** (`Ran 224 tests … OK`). Full output below and in [`docs/test-results.txt`](docs/test-results.txt).

![Test run](docs/screenshots/test-results.png)

| File | Tests | Covers |
| --- | ---: | --- |
| `test_pipeline.py` | 24 | every stage: positive, negative and boundary (e.g. 15 and 240 minutes pass, 14 and 241 fail; header-only file); failed stage → later stages skipped; running twice never double-counts |
| `test_models.py` | 32 | User subclasses (overridden `home_path`/`describe`, inherited `check_password`, private hash); workflow table; each `MatchRule` (overridden `score`, inherited `describe`); recursion base cases; matching uses subject and schedule only; certificate from one confirmed minute |
| `test_utils_and_exceptions.py` | 17 | `assertRaises` for **every** custom exception; time parsing, text cleaning, `Form` |
| `test_holidays.py` | 13 | Nager.Date with `mock.patch`: success, cache, timeout, HTTP error, connection error, bad JSON, retry pause, fallback; booking on a holiday refused |
| `test_api_auth_security.py` | 25 | sign-up, log-in, throttle, roles, pages; security headers, JSON 404/405/500, bad JSON, cross-site writes refused |
| `test_api_requests.py` | 30 | the full workflow over HTTP (request, accept, **pay**, log, confirm); double booking, back-to-back, past/Sunday/too-far dates, campus hours, lengths; edit/delete; log-hours rules |
| `test_transition_sweep.py` | 1 | **every** status change × every role through the real route (192 combinations in one test) |
| `test_api_roles.py` | 12 | one account as tutee and tutor: add a role, switch, log-in lands on the last role, refused cases (coordinator, unheld or duplicate role); never matched with yourself; no getting help while tutoring and no accepting while getting help; old databases get their roles |
| `test_api_admin.py` | 24 | subjects CRUD and loop check, users (editing details, new password logs the person out everywhere, mismatched or taken values refused), hours and certificates, tutor profile rules; the seed meets the 20-per-role / 20-per-table rule with no double bookings |
| `test_calendar.py` | 18 | cutting booked time out of free time (unit tests); free tutors per slot; booked, cancelled and your own sessions; Sundays, holidays (fixed list and API), past days, beyond the booking window; subject filter through prerequisite chains; tutor filter; month counts; who sees which sessions; bad ranges; log-in needed |
| `test_payments.py` | 28 | price maths and rounding; price saved on the request and redone on edit; a new rate only for new requests; rate rules; simulated pay and fail; a newer checkout replaces an older one; who may pay and when; amount never from the browser; unpaid sessions can't be logged; cancel → refund due, no-show keeps it; refunds marked once; Xendit mode with `mock.patch` (checkout address, simulated page off, paid once, wrong amount refused, expired, paid after cancel, provider down → 502); older databases get prices |

The same 10 contract tests also run against the AI version: `python -m unittest discover -s ai-slop -v` ([`docs/test-results-slop.txt`](docs/test-results-slop.txt)).

<details>
<summary><strong>Full output of <code>python -m unittest discover -s tests -v</code></strong> (224 tests)</summary>

```text
test_blank_password_keeps_the_old_one (test_api_admin.AccountManagementTests.test_blank_password_keeps_the_old_one) ... ok
test_coordinator_changes_own_password_and_stays_logged_in (test_api_admin.AccountManagementTests.test_coordinator_changes_own_password_and_stays_logged_in) ... ok
test_edit_name_email_program_and_year (test_api_admin.AccountManagementTests.test_edit_name_email_program_and_year) ... ok
test_mismatched_missing_short_or_taken_values_are_refused (test_api_admin.AccountManagementTests.test_mismatched_missing_short_or_taken_values_are_refused) ... ok
test_new_password_works_at_once_and_logs_the_person_out_everywhere (test_api_admin.AccountManagementTests.test_new_password_works_at_once_and_logs_the_person_out_everywhere) ... ok
test_only_coordinators_manage_accounts (test_api_admin.AccountManagementTests.test_only_coordinators_manage_accounts) ... ok
test_hours_certificates_and_outbox (test_api_admin.HoursApiTests.test_hours_certificates_and_outbox) ... ok
test_tutees_cannot_see_hours (test_api_admin.HoursApiTests.test_tutees_cannot_see_hours) ... ok
test_demo_log_ins_use_placeholder_names_no_one_else_has (test_api_admin.SeedTests.test_demo_log_ins_use_placeholder_names_no_one_else_has) ... ok
test_seed_meets_the_sample_data_rules_and_can_run_twice (test_api_admin.SeedTests.test_seed_meets_the_sample_data_rules_and_can_run_twice) ... ok
test_create_read_update_delete (test_api_admin.SubjectApiTests.test_create_read_update_delete) ... ok
test_duplicate_code_is_a_conflict (test_api_admin.SubjectApiTests.test_duplicate_code_is_a_conflict) ... ok
test_list_includes_prerequisite_chain (test_api_admin.SubjectApiTests.test_list_includes_prerequisite_chain) ... ok
test_prerequisite_loop_is_refused (test_api_admin.SubjectApiTests.test_prerequisite_loop_is_refused) ... ok
test_subject_used_by_sessions_cannot_be_deleted (test_api_admin.SubjectApiTests.test_subject_used_by_sessions_cannot_be_deleted) ... ok
test_validation (test_api_admin.SubjectApiTests.test_validation) ... ok
test_block_rules (test_api_admin.TutorProfileTests.test_block_rules) ... ok
test_needs_at_least_one_existing_subject (test_api_admin.TutorProfileTests.test_needs_at_least_one_existing_subject) ... ok
test_only_tutors_edit_profiles (test_api_admin.TutorProfileTests.test_only_tutors_edit_profiles) ... ok
test_overlapping_blocks_are_refused (test_api_admin.TutorProfileTests.test_overlapping_blocks_are_refused) ... ok
test_update_profile (test_api_admin.TutorProfileTests.test_update_profile) ... ok
test_cannot_deactivate_yourself (test_api_admin.UserAdminTests.test_cannot_deactivate_yourself) ... ok
test_deactivate_and_reactivate (test_api_admin.UserAdminTests.test_deactivate_and_reactivate) ... ok
test_list_filter_and_counts (test_api_admin.UserAdminTests.test_list_filter_and_counts) ... ok
test_deactivated_account_cannot_log_in_and_is_logged_out (test_api_auth_security.LoginTests.test_deactivated_account_cannot_log_in_and_is_logged_out) ... ok
test_login_and_logout (test_api_auth_security.LoginTests.test_login_and_logout) ... ok
test_missing_fields (test_api_auth_security.LoginTests.test_missing_fields) ... ok
test_too_many_failures_are_throttled (test_api_auth_security.LoginTests.test_too_many_failures_are_throttled) ... ok
test_wrong_password_and_unknown_email_get_the_same_message (test_api_auth_security.LoginTests.test_wrong_password_and_unknown_email_get_the_same_message) ... ok
test_cannot_self_register_as_coordinator (test_api_auth_security.RegisterTests.test_cannot_self_register_as_coordinator) ... ok
test_duplicate_email_is_a_conflict_ignoring_case (test_api_auth_security.RegisterTests.test_duplicate_email_is_a_conflict_ignoring_case) ... ok
test_invisible_characters_are_stripped_from_names (test_api_auth_security.RegisterTests.test_invisible_characters_are_stripped_from_names) ... ok
test_new_user_can_sign_up_and_is_logged_in (test_api_auth_security.RegisterTests.test_new_user_can_sign_up_and_is_logged_in) ... ok
test_password_length_boundaries (test_api_auth_security.RegisterTests.test_password_length_boundaries) ... ok
test_sql_in_a_name_is_stored_as_text (test_api_auth_security.RegisterTests.test_sql_in_a_name_is_stored_as_text) ... ok
test_validation_lists_every_bad_field (test_api_auth_security.RegisterTests.test_validation_lists_every_bad_field) ... ok
test_api_role_checks (test_api_auth_security.RoleAndPageTests.test_api_role_checks) ... ok
test_login_next_parameter_only_allows_local_paths (test_api_auth_security.RoleAndPageTests.test_login_next_parameter_only_allows_local_paths) ... ok
test_pages_redirect_visitors_to_login (test_api_auth_security.RoleAndPageTests.test_pages_redirect_visitors_to_login) ... ok
test_pages_send_other_roles_to_their_own_home (test_api_auth_security.RoleAndPageTests.test_pages_send_other_roles_to_their_own_home) ... ok
test_public_pages (test_api_auth_security.RoleAndPageTests.test_public_pages) ... ok
test_body_that_is_not_json (test_api_auth_security.SecurityAndErrorFormatTests.test_body_that_is_not_json) ... ok
test_cross_site_writes_are_refused (test_api_auth_security.SecurityAndErrorFormatTests.test_cross_site_writes_are_refused) ... ok
test_health (test_api_auth_security.SecurityAndErrorFormatTests.test_health) ... ok
test_security_headers (test_api_auth_security.SecurityAndErrorFormatTests.test_security_headers) ... ok
test_unexpected_errors_become_a_plain_500 (test_api_auth_security.SecurityAndErrorFormatTests.test_unexpected_errors_become_a_plain_500) ... ok
test_unknown_api_path_is_json_404 (test_api_auth_security.SecurityAndErrorFormatTests.test_unknown_api_path_is_json_404) ... ok
test_unknown_page_is_an_html_404 (test_api_auth_security.SecurityAndErrorFormatTests.test_unknown_page_is_an_html_404) ... ok
test_wrong_method_is_json_405 (test_api_auth_security.SecurityAndErrorFormatTests.test_wrong_method_is_json_405) ... ok
test_back_to_back_sessions_are_fine (test_api_requests.BookingRuleTests.test_back_to_back_sessions_are_fine) ... ok
test_campus_hours_boundaries (test_api_requests.BookingRuleTests.test_campus_hours_boundaries) ... ok
test_cancelled_requests_free_the_slot (test_api_requests.BookingRuleTests.test_cancelled_requests_free_the_slot) ... ok
test_duration_boundaries (test_api_requests.BookingRuleTests.test_duration_boundaries) ... ok
test_past_sunday_and_far_future_dates (test_api_requests.BookingRuleTests.test_past_sunday_and_far_future_dates) ... ok
test_search_says_at_once_when_you_already_have_a_session_then (test_api_requests.BookingRuleTests.test_search_says_at_once_when_you_already_have_a_session_then) ... ok
test_topic_is_required_and_capped (test_api_requests.BookingRuleTests.test_topic_is_required_and_capped) ... ok
test_tutee_cannot_be_in_two_sessions_at_once (test_api_requests.BookingRuleTests.test_tutee_cannot_be_in_two_sessions_at_once) ... ok
test_tutor_cannot_be_double_booked (test_api_requests.BookingRuleTests.test_tutor_cannot_be_double_booked) ... ok
test_tutor_not_qualified_for_the_subject (test_api_requests.BookingRuleTests.test_tutor_not_qualified_for_the_subject) ... ok
test_cannot_edit_or_delete_once_answered (test_api_requests.EditDeleteTests.test_cannot_edit_or_delete_once_answered) ... ok
test_delete_pending_request (test_api_requests.EditDeleteTests.test_delete_pending_request) ... ok
test_edit_cannot_move_into_a_clash (test_api_requests.EditDeleteTests.test_edit_cannot_move_into_a_clash) ... ok
test_other_tutees_requests_are_invisible (test_api_requests.EditDeleteTests.test_other_tutees_requests_are_invisible) ... ok
test_tutee_edits_a_pending_request (test_api_requests.EditDeleteTests.test_tutee_edits_a_pending_request) ... ok
test_cannot_accept_a_session_that_already_started (test_api_requests.LoggingHoursTests.test_cannot_accept_a_session_that_already_started) ... ok
test_cannot_log_before_the_session_starts (test_api_requests.LoggingHoursTests.test_cannot_log_before_the_session_starts) ... ok
test_cannot_log_twice (test_api_requests.LoggingHoursTests.test_cannot_log_twice) ... ok
test_decline_needs_a_reason (test_api_requests.LoggingHoursTests.test_decline_needs_a_reason) ... ok
test_logging_through_the_status_route_is_refused (test_api_requests.LoggingHoursTests.test_logging_through_the_status_route_is_refused) ... ok
test_minutes_boundaries (test_api_requests.LoggingHoursTests.test_minutes_boundaries) ... ok
test_no_show_only_after_start (test_api_requests.LoggingHoursTests.test_no_show_only_after_start) ... ok
test_invalid_query (test_api_requests.MatchingEndpointTests.test_invalid_query) ... ok
test_only_tutees_search (test_api_requests.MatchingEndpointTests.test_only_tutees_search) ... ok
test_ranks_direct_tutor_above_prerequisite_tutor (test_api_requests.MatchingEndpointTests.test_ranks_direct_tutor_above_prerequisite_tutor) ... ok
test_subject_nobody_tutors (test_api_requests.MatchingEndpointTests.test_subject_nobody_tutors) ... ok
test_tutor_outside_their_free_time_is_left_out (test_api_requests.MatchingEndpointTests.test_tutor_outside_their_free_time_is_left_out) ... ok
test_complete_workflow_counts_the_hours_once_confirmed (test_api_requests.WorkflowTests.test_complete_workflow_counts_the_hours_once_confirmed) ... ok
test_coordinator_resolves_disputes (test_api_requests.WorkflowTests.test_coordinator_resolves_disputes) ... ok
test_tutee_disputes_logged_hours (test_api_requests.WorkflowTests.test_tutee_disputes_logged_hours) ... ok
test_coordinator_sees_both_roles_and_counts_them_once_each (test_api_roles.AddAndSwitchRoleTests.test_coordinator_sees_both_roles_and_counts_them_once_each) ... ok
test_header_shows_a_switch_only_for_two_role_accounts (test_api_roles.AddAndSwitchRoleTests.test_header_shows_a_switch_only_for_two_role_accounts) ... ok
test_log_in_lands_on_the_role_used_last (test_api_roles.AddAndSwitchRoleTests.test_log_in_lands_on_the_role_used_last) ... ok
test_older_databases_get_each_account_its_role (test_api_roles.AddAndSwitchRoleTests.test_older_databases_get_each_account_its_role) ... ok
test_signing_up_again_with_the_same_email_points_to_adding_the_role (test_api_roles.AddAndSwitchRoleTests.test_signing_up_again_with_the_same_email_points_to_adding_the_role) ... ok
test_tutee_adds_tutor_role_then_switches_to_it (test_api_roles.AddAndSwitchRoleTests.test_tutee_adds_tutor_role_then_switches_to_it) ... ok
test_tutor_can_add_the_tutee_role (test_api_roles.AddAndSwitchRoleTests.test_tutor_can_add_the_tutee_role) ... ok
test_what_is_refused (test_api_roles.AddAndSwitchRoleTests.test_what_is_refused) ... ok
test_a_tutor_busy_getting_help_is_left_out_of_other_matches (test_api_roles.SafetyRuleTests.test_a_tutor_busy_getting_help_is_left_out_of_other_matches) ... ok
test_you_are_never_matched_with_yourself (test_api_roles.SafetyRuleTests.test_you_are_never_matched_with_yourself) ... ok
test_you_cannot_accept_a_session_while_you_are_getting_help (test_api_roles.SafetyRuleTests.test_you_cannot_accept_a_session_while_you_are_getting_help) ... ok
test_you_cannot_get_help_while_you_are_tutoring (test_api_roles.SafetyRuleTests.test_you_cannot_get_help_while_you_are_tutoring) ... ok
test_a_tutees_own_session_hides_that_time (test_calendar.CalendarApiTests.test_a_tutees_own_session_hides_that_time) ... ok
test_bad_ranges (test_calendar.CalendarApiTests.test_bad_ranges) ... ok
test_booked_time_is_not_offered (test_calendar.CalendarApiTests.test_booked_time_is_not_offered) ... ok
test_cancelled_sessions_free_the_time_again (test_calendar.CalendarApiTests.test_cancelled_sessions_free_the_time_again) ... ok
test_free_tutors_per_slot (test_calendar.CalendarApiTests.test_free_tutors_per_slot) ... ok
test_holiday_from_the_api_closes_the_day (test_calendar.CalendarApiTests.test_holiday_from_the_api_closes_the_day) ... ok
test_log_in_needed (test_calendar.CalendarApiTests.test_log_in_needed) ... ok
test_month_view_counts_free_tutors_without_slot_lists (test_calendar.CalendarApiTests.test_month_view_counts_free_tutors_without_slot_lists) ... ok
test_past_days_and_days_past_the_booking_window_are_closed (test_calendar.CalendarApiTests.test_past_days_and_days_past_the_booking_window_are_closed) ... ok
test_sessions_shown_to_each_person (test_calendar.CalendarApiTests.test_sessions_shown_to_each_person) ... ok
test_subject_filter_includes_tutors_of_later_subjects (test_calendar.CalendarApiTests.test_subject_filter_includes_tutors_of_later_subjects) ... ok
test_sunday_and_holidays_are_closed (test_calendar.CalendarApiTests.test_sunday_and_holidays_are_closed) ... ok
test_tutor_filter (test_calendar.CalendarApiTests.test_tutor_filter) ... ok
test_back_to_back_sessions_leave_no_gap (test_calendar.FreeIntervalTests.test_back_to_back_sessions_leave_no_gap) ... ok
test_busy_time_is_cut_out (test_calendar.FreeIntervalTests.test_busy_time_is_cut_out) ... ok
test_opening_time_trims_the_start (test_calendar.FreeIntervalTests.test_opening_time_trims_the_start) ... ok
test_pieces_too_short_to_book_are_dropped (test_calendar.FreeIntervalTests.test_pieces_too_short_to_book_are_dropped) ... ok
test_several_windows_and_no_busy (test_calendar.FreeIntervalTests.test_several_windows_and_no_busy) ... ok
test_booking_on_a_holiday_is_refused (test_holidays.HolidayEndpointTests.test_booking_on_a_holiday_is_refused) ... ok
test_endpoint_reports_the_fallback_with_a_friendly_message (test_holidays.HolidayEndpointTests.test_endpoint_reports_the_fallback_with_a_friendly_message) ... ok
test_endpoint_with_a_working_api (test_holidays.HolidayEndpointTests.test_endpoint_with_a_working_api) ... ok
test_year_out_of_range (test_holidays.HolidayEndpointTests.test_year_out_of_range) ... ok
test_connection_error_raises (test_holidays.HolidayServiceTests.test_connection_error_raises) ... ok
test_does_not_retry_right_after_a_failure (test_holidays.HolidayServiceTests.test_does_not_retry_right_after_a_failure) ... ok
test_holiday_on (test_holidays.HolidayServiceTests.test_holiday_on) ... ok
test_holidays_for_falls_back_to_fixed_dates (test_holidays.HolidayServiceTests.test_holidays_for_falls_back_to_fixed_dates) ... ok
test_http_error_status_raises (test_holidays.HolidayServiceTests.test_http_error_status_raises) ... ok
test_results_are_cached (test_holidays.HolidayServiceTests.test_results_are_cached) ... ok
test_success_returns_local_names_and_uses_a_timeout (test_holidays.HolidayServiceTests.test_success_returns_local_names_and_uses_a_timeout) ... ok
test_timeout_raises_holiday_service_error (test_holidays.HolidayServiceTests.test_timeout_raises_holiday_service_error) ... ok
test_unreadable_or_unexpected_reply_raises (test_holidays.HolidayServiceTests.test_unreadable_or_unexpected_reply_raises) ... ok
test_any_confirmed_minutes_earn_a_certificate (test_models.HoursTests.test_any_confirmed_minutes_earn_a_certificate) ... ok
test_summary_has_no_ranking_levels (test_models.HoursTests.test_summary_has_no_ranking_levels) ... ok
test_summary_splits_minutes_with_floor_division_and_modulo (test_models.HoursTests.test_summary_splits_minutes_with_floor_division_and_modulo) ... ok
test_base_rule_must_be_overridden (test_models.MatchRuleTests.test_base_rule_must_be_overridden) ... ok
test_describe_is_inherited_unchanged (test_models.MatchRuleTests.test_describe_is_inherited_unchanged) ... ok
test_matcher_accepts_a_custom_rule_list (test_models.MatchRuleTests.test_matcher_accepts_a_custom_rule_list) ... ok
test_matcher_breaks_ties_by_name (test_models.MatchRuleTests.test_matcher_breaks_ties_by_name) ... ok
test_matcher_ranks_best_first_and_drops_ruled_out_tutors (test_models.MatchRuleTests.test_matcher_ranks_best_first_and_drops_ruled_out_tutors) ... ok
test_matching_is_by_subject_and_schedule_only (test_models.MatchRuleTests.test_matching_is_by_subject_and_schedule_only) ... ok
test_schedule_rule_needs_a_window_that_covers_the_whole_session (test_models.MatchRuleTests.test_schedule_rule_needs_a_window_that_covers_the_whole_session) ... ok
test_schedule_rule_refuses_overlaps_but_allows_back_to_back (test_models.MatchRuleTests.test_schedule_rule_refuses_overlaps_but_allows_back_to_back) ... ok
test_subject_rule_scores_by_distance_in_the_prerequisite_chain (test_models.MatchRuleTests.test_subject_rule_scores_by_distance_in_the_prerequisite_chain) ... ok
test_base_case_cycle_stops (test_models.PrerequisiteRecursionTests.test_base_case_cycle_stops) ... ok
test_base_case_no_prerequisite (test_models.PrerequisiteRecursionTests.test_base_case_no_prerequisite) ... ok
test_chain_nearest_first (test_models.PrerequisiteRecursionTests.test_chain_nearest_first) ... ok
test_covered_subjects_keeps_the_shortest_distance (test_models.PrerequisiteRecursionTests.test_covered_subjects_keeps_the_shortest_distance) ... ok
test_would_create_cycle (test_models.PrerequisiteRecursionTests.test_would_create_cycle) ... ok
test_check_password_is_inherited_by_every_role (test_models.UserClassTests.test_check_password_is_inherited_by_every_role) ... ok
test_describe_is_overridden (test_models.UserClassTests.test_describe_is_overridden) ... ok
test_from_row_builds_the_right_child_class (test_models.UserClassTests.test_from_row_builds_the_right_child_class) ... ok
test_hash_password_salts_each_hash (test_models.UserClassTests.test_hash_password_salts_each_hash) ... ok
test_home_path_is_overridden_per_role (test_models.UserClassTests.test_home_path_is_overridden_per_role) ... ok
test_password_hash_is_private_and_never_serialized (test_models.UserClassTests.test_password_hash_is_private_and_never_serialized) ... ok
test_permissions_differ_by_role (test_models.UserClassTests.test_permissions_differ_by_role) ... ok
test_protected_first_name (test_models.UserClassTests.test_protected_first_name) ... ok
test_unknown_role_falls_back_to_the_parent_class (test_models.UserClassTests.test_unknown_role_falls_back_to_the_parent_class) ... ok
test_allowed_actions (test_models.WorkflowTests.test_allowed_actions) ... ok
test_assert_transition_raises_permission_denied_for_the_wrong_role (test_models.WorkflowTests.test_assert_transition_raises_permission_denied_for_the_wrong_role) ... ok
test_assert_transition_raises_transition_error_for_impossible_changes (test_models.WorkflowTests.test_assert_transition_raises_transition_error_for_impossible_changes) ... ok
test_can_transition (test_models.WorkflowTests.test_can_transition) ... ok
test_every_role_transition_is_also_a_workflow_transition (test_models.WorkflowTests.test_every_role_transition_is_also_a_workflow_transition) ... ok
test_final_statuses_have_no_way_out (test_models.WorkflowTests.test_final_statuses_have_no_way_out) ... ok
test_fresh_database_still_builds (test_payments.OldDatabaseTests.test_fresh_database_still_builds) ... ok
test_requests_made_before_prices_get_one (test_payments.OldDatabaseTests.test_requests_made_before_prices_get_one) ... ok
test_a_new_checkout_replaces_an_unfinished_one (test_payments.PayingTests.test_a_new_checkout_replaces_an_unfinished_one) ... ok
test_bad_outcome (test_payments.PayingTests.test_bad_outcome) ... ok
test_failed_checkout_can_be_tried_again (test_payments.PayingTests.test_failed_checkout_can_be_tried_again) ... ok
test_only_scheduled_unpaid_sessions_can_be_paid (test_payments.PayingTests.test_only_scheduled_unpaid_sessions_can_be_paid) ... ok
test_simulated_checkout_pays_the_saved_price (test_payments.PayingTests.test_simulated_checkout_pays_the_saved_price) ... ok
test_tutee_sees_what_to_pay (test_payments.PayingTests.test_tutee_sees_what_to_pay) ... ok
test_who_may_pay (test_payments.PayingTests.test_who_may_pay) ... ok
test_cancelling_a_paid_session_owes_a_refund (test_payments.PaymentAndLoggingTests.test_cancelling_a_paid_session_owes_a_refund) ... ok
test_cancelling_closes_an_open_checkout (test_payments.PaymentAndLoggingTests.test_cancelling_closes_an_open_checkout) ... ok
test_coordinator_marks_refunds_sent (test_payments.PaymentAndLoggingTests.test_coordinator_marks_refunds_sent) ... ok
test_no_show_keeps_the_payment (test_payments.PaymentAndLoggingTests.test_no_show_keeps_the_payment) ... ok
test_overview_counts_this_months_payments (test_payments.PaymentAndLoggingTests.test_overview_counts_this_months_payments) ... ok
test_unpaid_session_cannot_be_logged (test_payments.PaymentAndLoggingTests.test_unpaid_session_cannot_be_logged) ... ok
test_new_rate_applies_to_new_requests_only (test_payments.PricingTests.test_new_rate_applies_to_new_requests_only) ... ok
test_price_is_rate_times_length_rounded_to_the_peso (test_payments.PricingTests.test_price_is_rate_times_length_rounded_to_the_peso) ... ok
test_rate_change_is_audited (test_payments.PricingTests.test_rate_change_is_audited) ... ok
test_rate_rules (test_payments.PricingTests.test_rate_rules) ... ok
test_request_saves_its_price_and_an_edit_reprices_it (test_payments.PricingTests.test_request_saves_its_price_and_an_edit_reprices_it) ... ok
test_a_different_amount_is_not_accepted (test_payments.XenditModeTests.test_a_different_amount_is_not_accepted) ... ok
test_checkout_is_xendits_page_and_the_return_address_is_ours (test_payments.XenditModeTests.test_checkout_is_xendits_page_and_the_return_address_is_ours) ... ok
test_expired_invoice (test_payments.XenditModeTests.test_expired_invoice) ... ok
test_paid_after_the_session_was_cancelled_becomes_a_refund (test_payments.XenditModeTests.test_paid_after_the_session_was_cancelled_becomes_a_refund) ... ok
test_provider_down_is_a_502_and_the_attempt_is_marked_failed (test_payments.XenditModeTests.test_provider_down_is_a_502_and_the_attempt_is_marked_failed) ... ok
test_return_checks_xendit_and_marks_it_paid_once (test_payments.XenditModeTests.test_return_checks_xendit_and_marks_it_paid_once) ... ok
test_simulated_checkout_is_switched_off (test_payments.XenditModeTests.test_simulated_checkout_is_switched_off) ... ok
test_someone_elses_payment_cant_be_checked (test_payments.XenditModeTests.test_someone_elses_payment_cant_be_checked) ... ok
test_header_only_file_gives_zero_rows (test_pipeline.AcquireTests.test_header_only_file_gives_zero_rows) ... ok
test_loads_holidays_and_notes_the_fallback (test_pipeline.AcquireTests.test_loads_holidays_and_notes_the_fallback) ... ok
test_missing_column_fails_the_stage (test_pipeline.AcquireTests.test_missing_column_fails_the_stage) ... ok
test_missing_file_fails_the_stage (test_pipeline.AcquireTests.test_missing_file_fails_the_stage) ... ok
test_reads_rows_with_their_spreadsheet_row_numbers (test_pipeline.AcquireTests.test_reads_rows_with_their_spreadsheet_row_numbers) ... ok
test_duplicates_are_rejected_and_point_to_the_first_copy (test_pipeline.CleanTests.test_duplicates_are_rejected_and_point_to_the_first_copy) ... ok
test_normalises_values (test_pipeline.CleanTests.test_normalises_values) ... ok
test_same_people_at_a_different_time_is_not_a_duplicate (test_pipeline.CleanTests.test_same_people_at_a_different_time_is_not_a_duplicate) ... ok
test_failed_stage_marks_later_stages_skipped (test_pipeline.FullRunTests.test_failed_stage_marks_later_stages_skipped) ... ok
test_full_run_logs_every_stage_and_rejection (test_pipeline.FullRunTests.test_full_run_logs_every_stage_and_rejection) ... ok
test_pipeline_endpoints (test_pipeline.FullRunTests.test_pipeline_endpoints) ... ok
test_running_twice_never_counts_hours_twice (test_pipeline.FullRunTests.test_running_twice_never_counts_hours_twice) ... ok
test_the_real_sample_file_imports (test_pipeline.FullRunTests.test_the_real_sample_file_imports) ... ok
test_process_computes_minutes_and_totals (test_pipeline.ProcessStoreServeTests.test_process_computes_minutes_and_totals) ... ok
test_process_with_no_rows (test_pipeline.ProcessStoreServeTests.test_process_with_no_rows) ... ok
test_serve_writes_the_hours_report (test_pipeline.ProcessStoreServeTests.test_serve_writes_the_hours_report) ... ok
test_store_inserts_counted_paper_hours_and_skips_repeats (test_pipeline.ProcessStoreServeTests.test_store_inserts_counted_paper_hours_and_skips_repeats) ... ok
test_process_must_be_overridden (test_pipeline.StageBaseTests.test_process_must_be_overridden) ... ok
test_run_records_time_and_counts_even_when_a_stage_fails (test_pipeline.StageBaseTests.test_run_records_time_and_counts_even_when_a_stage_fails) ... ok
test_a_person_cannot_log_hours_tutoring_themselves (test_pipeline.ValidateTests.test_a_person_cannot_log_hours_tutoring_themselves) ... ok
test_each_bad_row_is_rejected_with_a_reason (test_pipeline.ValidateTests.test_each_bad_row_is_rejected_with_a_reason) ... ok
test_good_row_passes (test_pipeline.ValidateTests.test_good_row_passes) ... ok
test_one_bad_row_does_not_stop_the_others (test_pipeline.ValidateTests.test_one_bad_row_does_not_stop_the_others) ... ok
test_session_length_boundaries (test_pipeline.ValidateTests.test_session_length_boundaries) ... ok
test_every_transition_for_every_role (test_transition_sweep.TransitionSweepTests.test_every_transition_for_every_role) ... ok
test_every_api_error_has_its_status_code (test_utils_and_exceptions.CustomExceptionTests.test_every_api_error_has_its_status_code) ... ok
test_everything_shares_one_base_class (test_utils_and_exceptions.CustomExceptionTests.test_everything_shares_one_base_class) ... ok
test_fields_are_included_when_present (test_utils_and_exceptions.CustomExceptionTests.test_fields_are_included_when_present) ... ok
test_holiday_service_error (test_utils_and_exceptions.CustomExceptionTests.test_holiday_service_error) ... ok
test_pipeline_errors (test_utils_and_exceptions.CustomExceptionTests.test_pipeline_errors) ... ok
test_transition_error_is_a_conflict (test_utils_and_exceptions.CustomExceptionTests.test_transition_error_is_a_conflict) ... ok
test_collects_one_message_per_field (test_utils_and_exceptions.FormTests.test_collects_one_message_per_field) ... ok
test_id_list_removes_duplicates_with_a_set (test_utils_and_exceptions.FormTests.test_id_list_removes_duplicates_with_a_set) ... ok
test_integer_rules (test_utils_and_exceptions.FormTests.test_integer_rules) ... ok
test_non_object_body_is_rejected (test_utils_and_exceptions.FormTests.test_non_object_body_is_rejected) ... ok
test_clean_payload_skips_passwords_and_goes_into_lists (test_utils_and_exceptions.TextTests.test_clean_payload_skips_passwords_and_goes_into_lists) ... ok
test_clean_text_removes_invisible_characters_and_extra_spaces (test_utils_and_exceptions.TextTests.test_clean_text_removes_invisible_characters_and_extra_spaces) ... ok
test_formatting (test_utils_and_exceptions.TimeTests.test_formatting) ... ok
test_overlaps_is_exclusive_at_the_edges (test_utils_and_exceptions.TimeTests.test_overlaps_is_exclusive_at_the_edges) ... ok
test_parse_date_rejects_impossible_dates (test_utils_and_exceptions.TimeTests.test_parse_date_rejects_impossible_dates) ... ok
test_parse_time (test_utils_and_exceptions.TimeTests.test_parse_time) ... ok
test_today_is_manila_time_even_when_the_server_is_on_utc (test_utils_and_exceptions.TimeTests.test_today_is_manila_time_even_when_the_server_is_on_utc) ... ok

----------------------------------------------------------------------
Ran 224 tests in 40.439s

OK
```

</details>

## 14. Deployment

**Host:** Railway, project `peerhours`, service `peerhours`, deployed from `main` of this repository.

| Setting | Value |
| --- | --- |
| Build | `pip install -r requirements.txt` (Railway detects Python; `.python-version` = 3.12) |
| Start | `gunicorn app:app --bind 0.0.0.0:$PORT --workers 2 --timeout 60 --preload` (`Procfile`) |
| Volume | `peerhours-volume` mounted at `/data`; `DATABASE_PATH=/data/peerhours.db` |
| Variables | every variable in `.env.example`, with `SESSION_COOKIE_SECURE=true`, a fresh `SECRET_KEY` and the Xendit test key |
| Domain | https://peerhours.up.railway.app |

On first start the empty database is seeded automatically. `--preload` makes this happen once, before the two workers start. Afterwards the whole user test (sign-up, matching, request, edit, delete, accept, coordinator views, pipeline run) was run in a real browser against the live URL.

**Free-tier limits we ran into:** Railway's free plan gives $1 of usage a month and the service **sleeps when idle**. The first visit after a quiet period takes several seconds while it wakes. Open the site a few minutes before presenting. Data survives sleeps and redeploys because SQLite lives on the volume, not in the container.

## 15. AI slop vs. engineered

`ai-slop/` holds what an AI tool produced from **one short prompt**, *"Make a peer tutoring matching system with Flask"*, accepted without changes. It is **never deployed**. Side by side at **[/compare](https://peerhours.up.railway.app/compare)**.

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
| Tests | none; **1/10** contract tests pass | 224 unit tests; **10/10** contract tests pass |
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
