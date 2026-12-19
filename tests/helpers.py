"""Shared test setup: a fresh temporary database per test and small fixtures.

Imported first by every test module, so these environment variables are
set before config.py is read: tests never touch data/peerhours.db and
never seed the real sample data by accident.
"""

import os
import shutil
import tempfile
import unittest
from datetime import timedelta
from unittest import mock

_TMP = tempfile.mkdtemp(prefix="peerhours-tests-")
os.environ["DATABASE_PATH"] = os.path.join(_TMP, "import-time.db")
os.environ["AUTO_SEED"] = "false"
# Payments run in simulated mode in tests, whatever .env says; the Xendit
# tests set a fake key themselves. (load_dotenv never overrides a set value.)
os.environ["XENDIT_SECRET_KEY"] = ""

import requests  # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402

from app import create_app  # noqa: E402
from db import connect  # noqa: E402
from services import holidays, users  # noqa: E402
from services.timeutil import today  # noqa: E402

# Cheap hash for fixtures: the real one (scrypt) is slow on purpose.
FAST_HASH = generate_password_hash("secret123", method="pbkdf2:sha256:1000")
PASSWORD = "secret123"


def next_open_day(min_days_ahead=2):
    """A future Monday–Friday that isn't a fixed-date holiday."""
    day = today() + timedelta(days=min_days_ahead)
    fixed = {f"{day.year}-{md}" for md, _ in holidays.FIXED_HOLIDAYS} | {f"{day.year + 1}-{md}" for md, _ in holidays.FIXED_HOLIDAYS}
    while day.weekday() >= 5 or day.isoformat() in fixed:
        day += timedelta(days=1)
    return day


def last_open_day():
    """A past Monday–Friday (for sessions that already happened)."""
    day = today() - timedelta(days=3)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


class AppTestCase(unittest.TestCase):
    """Fresh app + database for each test, with a few people and subjects."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(dir=_TMP)
        self.db_path = os.path.join(self.tmp, "test.db")
        self.app = create_app({"DATABASE_PATH": self.db_path, "TESTING": True, "AUTO_SEED": False})
        self.client = self.app.test_client()
        self.conn = connect(self.db_path)

        # No test ever calls the real holiday API: it "fails", so the
        # fixed-date fallback is used. Tests of the API itself patch it differently.
        holidays.clear_cache()
        users.reset_login_throttle()
        self._holiday_patch = mock.patch("services.holidays.requests.get", side_effect=requests.ConnectionError("offline"))
        self._holiday_patch.start()
        self.addCleanup(self._holiday_patch.stop)
        self.fixtures()

    def tearDown(self):
        self.conn.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---- fixtures ----------------------------------------------------------
    def add_user(self, role, name, email, program="BSIT", year=2, active=1):
        return self.conn.execute(
            "INSERT INTO users (role, full_name, email, password_hash, program, year_level, is_active) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (role, name, email, FAST_HASH, program, year, active),
        ).lastrowid

    def add_subject(self, code, title, prerequisite_id=None):
        return self.conn.execute(
            "INSERT INTO subjects (code, title, prerequisite_id) VALUES (?, ?, ?)", (code, title, prerequisite_id)
        ).lastrowid

    def fixtures(self):
        self.cc101 = self.add_subject("CC101", "Programming 1")
        self.cc102 = self.add_subject("CC102", "Programming 2", self.cc101)
        self.cc103 = self.add_subject("CC103", "Data Structures", self.cc102)
        self.math = self.add_subject("MATH101", "College Algebra")
        self.tutee = self.add_user("tutee", "Ana Reyes", "ana@test.example")
        self.tutee2 = self.add_user("tutee", "Ben Cruz", "ben@test.example")
        self.tutor = self.add_user("tutor", "Tina Santos", "tina@test.example", "BSCS", 4)
        self.tutor2 = self.add_user("tutor", "Tom Lim", "tom@test.example", "BSCS", 3)
        self.coord = self.add_user("coordinator", "Cora Ramos", "cora@test.example", "Student Services", None)
        # Tina tutors Data Structures (so also CC102, CC101 via prerequisites); Tom tutors CC101 only.
        self.conn.execute("INSERT INTO tutor_subjects VALUES (?, ?)", (self.tutor, self.cc103))
        self.conn.execute("INSERT INTO tutor_subjects VALUES (?, ?)", (self.tutor2, self.cc101))
        for weekday in range(6):
            self.conn.execute("INSERT INTO availability (tutor_id, weekday, start_minute, end_minute) VALUES (?, ?, ?, ?)", (self.tutor, weekday, 8 * 60, 17 * 60))
            self.conn.execute("INSERT INTO availability (tutor_id, weekday, start_minute, end_minute) VALUES (?, ?, ?, ?)", (self.tutor2, weekday, 13 * 60, 17 * 60))

    def insert_request(self, status="pending", day=None, start=9 * 60, duration=60, tutee=None, tutor=None, subject=None, logged_minutes=None, paid=None):
        """A request straight into the database. Past "pending", it is paid
        (as it would be in real use) unless the test passes paid=False."""
        day = day or next_open_day()
        request_id = self.conn.execute(
            """INSERT INTO requests (tutee_id, tutor_id, subject_id, topic, session_date, start_minute, duration_minutes, status, price)
               VALUES (?, ?, ?, 'Help with linked lists', ?, ?, ?, ?, ?)""",
            (tutee or self.tutee, tutor or self.tutor, subject or self.cc103, day.isoformat(), start, duration, status, (duration * 150 + 30) // 60),
        ).lastrowid
        if paid is None:
            paid = status in ("scheduled", "logged", "confirmed", "disputed", "voided", "no_show")
        if paid:
            self.add_payment(request_id, "paid")
        if logged_minutes is not None or status in ("logged", "confirmed", "disputed", "voided"):
            self.conn.execute(
                "INSERT INTO session_logs (request_id, tutor_id, tutee_id, subject_id, session_date, minutes, counted) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (request_id, tutor or self.tutor, tutee or self.tutee, subject or self.cc103, day.isoformat(), logged_minutes or duration, 1 if status == "confirmed" else 0),
            )
        return request_id

    def add_payment(self, request_id, status="paid", provider="simulated"):
        amount = self.conn.execute("SELECT price FROM requests WHERE id = ?", (request_id,)).fetchone()[0]
        return self.conn.execute(
            """INSERT INTO payments (request_id, amount, status, provider, reference_no, created_at, paid_at, updated_at)
               VALUES (?, ?, ?, ?, ?, '2026-12-01 09:00:00', '2026-12-01 09:00:00', '2026-12-01 09:00:00')""",
            (request_id, amount, status, provider, f"PH-TEST-{request_id}-{status}"),
        ).lastrowid

    def payment_status(self, payment_id):
        return self.conn.execute("SELECT status FROM payments WHERE id = ?", (payment_id,)).fetchone()[0]

    # ---- HTTP helpers ------------------------------------------------------
    def login(self, email, password=PASSWORD):
        response = self.client.post("/api/auth/login", json={"email": email, "password": password})
        self.assertEqual(response.status_code, 200, response.get_json())
        return response

    def login_as(self, who):
        emails = {"tutee": "ana@test.example", "tutee2": "ben@test.example", "tutor": "tina@test.example", "tutor2": "tom@test.example", "coordinator": "cora@test.example"}
        self.client.post("/api/auth/logout")
        return self.login(emails[who])

    def request_body(self, **overrides):
        body = {
            "tutor_id": self.tutor,
            "subject_id": self.cc103,
            "topic": "Linked lists and recursion",
            "session_date": next_open_day().isoformat(),
            "start_time": "09:00",
            "duration_minutes": 60,
        }
        body.update(overrides)
        return body

    def status_of(self, request_id):
        return self.conn.execute("SELECT status FROM requests WHERE id = ?", (request_id,)).fetchone()[0]

    def assertError(self, response, status, contains=None):
        self.assertEqual(response.status_code, status, response.get_data(as_text=True))
        body = response.get_json()
        self.assertIsInstance(body, dict)
        self.assertIn("error", body)
        if contains:
            self.assertIn(contains.lower(), body["error"].lower())
        return body
