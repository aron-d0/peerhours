-- PeerHours database schema (SQLite).
-- Times of day are stored as minutes after midnight (13:30 -> 810), so
-- overlap checks are plain integer comparisons. Dates are ISO text
-- (YYYY-MM-DD), which SQLite sorts and compares correctly as strings.

PRAGMA foreign_keys = ON;

-- users.role is the role the account acts as by default (the one it signed
-- up with, then the one it used last), so log-in lands there. Every role an
-- account HOLDS is in user_roles: a student can be a tutee and a tutor.
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY,
    role          TEXT    NOT NULL CHECK (role IN ('tutee', 'tutor', 'coordinator')),
    full_name     TEXT    NOT NULL,
    email         TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT    NOT NULL,
    program       TEXT    NOT NULL DEFAULT '',
    year_level    INTEGER CHECK (year_level IS NULL OR year_level BETWEEN 1 AND 5),
    bio           TEXT    NOT NULL DEFAULT '',
    is_active     INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS user_roles (
    user_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role     TEXT    NOT NULL CHECK (role IN ('tutee', 'tutor', 'coordinator')),
    added_at TEXT    NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, role)
);

-- Every new account holds the role it was created with, however it was
-- created (sign-up, seed, the coordinator script, a test fixture).
CREATE TRIGGER IF NOT EXISTS users_first_role AFTER INSERT ON users
BEGIN
    INSERT OR IGNORE INTO user_roles (user_id, role) VALUES (NEW.id, NEW.role);
END;

-- Databases made before user_roles existed: give each account its role.
INSERT OR IGNORE INTO user_roles (user_id, role)
    SELECT id, role FROM users WHERE id NOT IN (SELECT user_id FROM user_roles);

-- A subject may require another one first (Data Structures needs
-- Programming 2, which needs Programming 1). Matching walks this chain.
CREATE TABLE IF NOT EXISTS subjects (
    id              INTEGER PRIMARY KEY,
    code            TEXT NOT NULL UNIQUE COLLATE NOCASE,
    title           TEXT NOT NULL,
    prerequisite_id INTEGER REFERENCES subjects(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS tutor_subjects (
    tutor_id   INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    PRIMARY KEY (tutor_id, subject_id)
);

-- A tutor's free times: weekday 0 = Monday ... 5 = Saturday (no Sunday sessions).
CREATE TABLE IF NOT EXISTS availability (
    id           INTEGER PRIMARY KEY,
    tutor_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    weekday      INTEGER NOT NULL CHECK (weekday BETWEEN 0 AND 5),
    start_minute INTEGER NOT NULL CHECK (start_minute BETWEEN 0 AND 1439),
    end_minute   INTEGER NOT NULL CHECK (end_minute BETWEEN 1 AND 1440),
    CHECK (end_minute > start_minute)
);

-- A tutee's request to one chosen tutor, from "pending" to "confirmed".
-- The allowed status changes live in models/request.py (STATUS_TRANSITIONS).
CREATE TABLE IF NOT EXISTS requests (
    id               INTEGER PRIMARY KEY,
    tutee_id         INTEGER NOT NULL REFERENCES users(id),
    tutor_id         INTEGER NOT NULL REFERENCES users(id),
    subject_id       INTEGER NOT NULL REFERENCES subjects(id),
    topic            TEXT    NOT NULL,
    session_date     TEXT    NOT NULL,
    start_minute     INTEGER NOT NULL,
    duration_minutes INTEGER NOT NULL,
    status           TEXT    NOT NULL DEFAULT 'pending',
    status_note      TEXT    NOT NULL DEFAULT '',
    match_score      INTEGER,
    price            INTEGER NOT NULL DEFAULT 0 CHECK (price >= 0),
    created_at       TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at       TEXT    NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_requests_tutor_date ON requests (tutor_id, session_date);
CREATE INDEX IF NOT EXISTS idx_requests_tutee_date ON requests (tutee_id, session_date);

-- Service hours. A row only counts toward a tutor's hours once counted = 1:
-- confirmed by the tutee (source 'app') or signed on paper and imported
-- by the pipeline (source 'paper').
CREATE TABLE IF NOT EXISTS session_logs (
    id           INTEGER PRIMARY KEY,
    request_id   INTEGER UNIQUE REFERENCES requests(id) ON DELETE CASCADE,
    tutor_id     INTEGER NOT NULL REFERENCES users(id),
    tutee_id     INTEGER REFERENCES users(id),
    subject_id   INTEGER REFERENCES subjects(id),
    session_date TEXT    NOT NULL,
    minutes      INTEGER NOT NULL CHECK (minutes > 0),
    notes        TEXT    NOT NULL DEFAULT '',
    source       TEXT    NOT NULL DEFAULT 'app' CHECK (source IN ('app', 'paper')),
    counted      INTEGER NOT NULL DEFAULT 0,
    import_key   TEXT UNIQUE,
    logged_at    TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- Every change a person makes, for "who did this?" questions.
CREATE TABLE IF NOT EXISTS audit_log (
    id         INTEGER PRIMARY KEY,
    actor_id   INTEGER REFERENCES users(id) ON DELETE SET NULL,
    action     TEXT NOT NULL,
    target     TEXT NOT NULL DEFAULT '',
    detail     TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Match notices. Sending real e-mail needs a paid or verified sender, so
-- messages are written here instead (simulated e-mail; see the README).
CREATE TABLE IF NOT EXISTS outbox (
    id         INTEGER PRIMARY KEY,
    to_email   TEXT NOT NULL,
    subject    TEXT NOT NULL,
    body       TEXT NOT NULL,
    request_id INTEGER REFERENCES requests(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Payments for tutoring sessions. A tutee pays once the tutor accepts.
-- Amounts are whole pesos and always copied from requests.price on the
-- server, never taken from the browser.
--   pending     checkout opened, not paid yet
--   paid        money received (Xendit test mode or the simulated checkout)
--   failed      the checkout was refused or abandoned
--   expired     a newer checkout replaced it, or Xendit let it lapse
--   refund_due  paid, then the session was cancelled: the coordinator owes it back
--   refunded    the coordinator marked the refund as done
CREATE TABLE IF NOT EXISTS payments (
    id                  INTEGER PRIMARY KEY,
    request_id          INTEGER NOT NULL REFERENCES requests(id) ON DELETE CASCADE,
    amount              INTEGER NOT NULL CHECK (amount > 0),
    status              TEXT    NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending', 'paid', 'failed', 'expired', 'refund_due', 'refunded')),
    provider            TEXT    NOT NULL CHECK (provider IN ('xendit', 'simulated')),
    reference_no        TEXT    NOT NULL UNIQUE,
    provider_invoice_id TEXT,
    checkout_url        TEXT,
    channel             TEXT,
    created_at          TEXT    NOT NULL,
    paid_at             TEXT,
    updated_at          TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_payments_request ON payments (request_id);
-- A session is paid for at most once, whatever happens next.
CREATE UNIQUE INDEX IF NOT EXISTS idx_payments_one_paid ON payments (request_id)
    WHERE status IN ('paid', 'refund_due', 'refunded');

-- Settings the coordinator can change (for now only the hourly rate).
CREATE TABLE IF NOT EXISTS settings (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Processing pipeline run log: one row per run, one per stage, one per rejected row.
CREATE TABLE IF NOT EXISTS pipeline_runs (
    id          INTEGER PRIMARY KEY,
    source_file TEXT    NOT NULL,
    status      TEXT    NOT NULL,
    records_in  INTEGER NOT NULL DEFAULT 0,
    records_out INTEGER NOT NULL DEFAULT 0,
    rejected    INTEGER NOT NULL DEFAULT 0,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    started_at  TEXT    NOT NULL,
    message     TEXT    NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS pipeline_stage_runs (
    id          INTEGER PRIMARY KEY,
    run_id      INTEGER NOT NULL REFERENCES pipeline_runs(id) ON DELETE CASCADE,
    position    INTEGER NOT NULL,
    stage       TEXT    NOT NULL,
    status      TEXT    NOT NULL,
    records_in  INTEGER NOT NULL DEFAULT 0,
    records_out INTEGER NOT NULL DEFAULT 0,
    errors      INTEGER NOT NULL DEFAULT 0,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    message     TEXT    NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS pipeline_rejections (
    id         INTEGER PRIMARY KEY,
    run_id     INTEGER NOT NULL REFERENCES pipeline_runs(id) ON DELETE CASCADE,
    row_number INTEGER NOT NULL,
    stage      TEXT    NOT NULL,
    reason     TEXT    NOT NULL
);
