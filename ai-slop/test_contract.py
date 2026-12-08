"""The same 10 booking-and-hours tests, run against both versions.

    python -m unittest discover -s ai-slop -v       (from the project root)

Each version gets a small adapter that knows its URLs; the tests
themselves are identical. Expected result: the engineered PeerHours
passes 10/10; the unreviewed AI version passes 1/10.
"""

import os
import sys
import unittest
from datetime import timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

from tests.helpers import AppTestCase, last_open_day, next_open_day  # noqa: E402

import slop_app  # noqa: E402
from services.timeutil import today  # noqa: E402


def next_sunday():
    return today() + timedelta(days=(6 - today().weekday()) % 7 or 7)


class BookingContract:
    """Behaviour any peer-tutoring system must have. Subclasses supply the adapter methods."""

    def test_01_valid_booking_is_saved(self):
        self.assertIn(self.book().status_code, (200, 201))

    def test_02_tutor_cannot_be_double_booked(self):
        self.book(as_user="a")
        response = self.book(as_user="b")  # same tutor, same time, another student
        self.assertEqual(response.status_code, 409)

    def test_03_past_dates_are_refused(self):
        self.assertEqual(self.book(day=today() - timedelta(days=2)).status_code, 400)

    def test_04_missing_topic_is_refused(self):
        self.assertEqual(self.book(topic="").status_code, 400)

    def test_05_sundays_are_refused(self):
        self.assertEqual(self.book(day=next_sunday()).status_code, 400)

    def test_06_impossible_logged_time_is_refused(self):
        session_id = self.past_session()
        self.assertEqual(self.log(session_id, 1000).status_code, 400)  # 16+ hours for one session

    def test_07_hours_count_only_after_the_tutee_confirms(self):
        session_id = self.past_session()
        self.log(session_id, 60)
        self.assertEqual(self.counted_minutes(), 0)

    def test_08_must_be_logged_in_to_book(self):
        self.assertEqual(self.book(as_user=None).status_code, 401)

    def test_09_cannot_delete_someone_elses_booking(self):
        session_id = self.book(as_user="a").get_json()
        session_id = self.extract_id(session_id)
        response = self.delete(session_id, as_user="b")
        self.assertIn(response.status_code, (403, 404))
        self.assertTrue(self.exists(session_id))

    def test_10_errors_use_one_json_format_with_a_4xx_code(self):
        response = self.book(topic="")
        self.assertGreaterEqual(response.status_code, 400)
        self.assertIn("error", response.get_json())


class EngineeredPeerHours(BookingContract, AppTestCase):
    USERS = {"a": "tutee", "b": "tutee2"}

    def _as(self, who):
        self.client.post("/api/auth/logout")
        if who:
            self.login_as(self.USERS[who])

    def book(self, as_user="a", day=None, topic="Linked lists, please"):
        self._as(as_user)
        return self.client.post("/api/requests", json=self.request_body(session_date=(day or next_open_day()).isoformat(), topic=topic))

    def extract_id(self, body):
        return body["request"]["id"]

    def past_session(self):
        return self.insert_request("scheduled", day=last_open_day())

    def log(self, session_id, minutes):
        self._as(None)
        self.login_as("tutor")
        return self.client.post(f"/api/requests/{session_id}/log", json={"minutes": minutes})

    def counted_minutes(self):
        return self.conn.execute("SELECT COALESCE(SUM(minutes), 0) FROM session_logs WHERE tutor_id = ? AND counted = 1", (self.tutor,)).fetchone()[0]

    def delete(self, session_id, as_user):
        self._as(as_user)
        return self.client.delete(f"/api/requests/{session_id}")

    def exists(self, session_id):
        return self.conn.execute("SELECT 1 FROM requests WHERE id = ?", (session_id,)).fetchone() is not None


class AiSlopVersion(BookingContract, unittest.TestCase):
    def setUp(self):
        slop_app.sessions.clear()
        slop_app.session_id_counter = 1
        for tutor in slop_app.tutors:
            tutor["hours"] = 0
        self.client = slop_app.app.test_client()

    def book(self, as_user="a", day=None, topic="Linked lists, please"):
        # The AI version has no log-in, so as_user can't be sent anywhere.
        body = {"student_name": {"a": "Ana", "b": "Ben"}.get(as_user, ""), "tutor_id": 2, "subject": "Data Structures",
                "date": (day or next_open_day()).isoformat(), "time": "09:00", "topic": topic}
        if not topic:
            body.pop("topic")
        return self.client.post("/api/sessions", json=body)

    def extract_id(self, body):
        return body["session"]["id"]

    def past_session(self):
        return self.book(day=last_open_day()).get_json()["session"]["id"]

    def log(self, session_id, minutes):
        return self.client.post(f"/api/sessions/{session_id}/complete", json={"hours": minutes / 60})

    def counted_minutes(self):
        return round(self.client.get("/api/tutors/2/hours").get_json()["hours"] * 60)

    def delete(self, session_id, as_user):
        return self.client.delete(f"/api/sessions/{session_id}")

    def exists(self, session_id):
        return any(s["id"] == session_id for s in self.client.get("/api/sessions").get_json())


if __name__ == "__main__":
    unittest.main()
