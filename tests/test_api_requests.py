"""The main workflow over HTTP: match, request, accept, log, confirm (and what must fail)."""

from datetime import timedelta

from tests.helpers import AppTestCase, last_open_day, next_open_day

from services.timeutil import today


class MatchingEndpointTests(AppTestCase):
    def query(self, **changes):
        params = {"subject_id": self.cc101, "session_date": next_open_day().isoformat(), "start_time": "14:00", "duration_minutes": 60}
        params.update(changes)
        return self.client.get("/api/matches", query_string=params)

    def test_ranks_direct_tutor_above_prerequisite_tutor(self):
        self.login_as("tutee")
        matches = self.query().get_json()["matches"]
        # Tom tutors CC101 directly; Tina tutors CC103, two steps after CC101.
        self.assertEqual([m["tutor"]["full_name"] for m in matches], ["Tom Lim", "Tina Santos"])
        self.assertGreater(matches[0]["score"], matches[1]["score"])

    def test_tutor_outside_their_free_time_is_left_out(self):
        self.login_as("tutee")
        names = [m["tutor"]["full_name"] for m in self.query(start_time="09:00").get_json()["matches"]]
        self.assertEqual(names, ["Tina Santos"])  # Tom is free only from 13:00

    def test_subject_nobody_tutors(self):
        self.login_as("tutee")
        self.assertEqual(self.query(subject_id=self.math).get_json()["count"], 0)

    def test_invalid_query(self):
        self.login_as("tutee")
        body = self.assertError(self.query(start_time="25:00", duration_minutes=20), 400)
        self.assertEqual(set(body["fields"]), {"start_time", "duration_minutes"})

    def test_only_tutees_search(self):
        self.login_as("tutor")
        self.assertError(self.query(), 403)


class WorkflowTests(AppTestCase):
    def test_complete_workflow_counts_the_hours_once_confirmed(self):
        # 1. The tutee requests Tina.
        self.login_as("tutee")
        created = self.client.post("/api/requests", json=self.request_body())
        self.assertEqual(created.status_code, 201)
        request_id = created.get_json()["request"]["id"]
        self.assertEqual(created.get_json()["request"]["status"], "pending")
        outbox = self.conn.execute("SELECT to_email FROM outbox").fetchall()
        self.assertEqual([r[0] for r in outbox], ["tina@test.example"])

        # 2. Tina accepts.
        self.login_as("tutor")
        accepted = self.client.put(f"/api/requests/{request_id}/status", json={"status": "scheduled"})
        self.assertEqual(accepted.get_json()["request"]["status"], "scheduled")

        # 3. The tutee pays (simulated checkout: no Xendit key in tests): ₱150 for one hour.
        self.login_as("tutee")
        started = self.client.post(f"/api/requests/{request_id}/payments")
        self.assertEqual(started.status_code, 201, started.get_json())
        self.assertEqual((started.get_json()["amount"], started.get_json()["mode"]), (150, "simulated"))
        payment_id = started.get_json()["payment_id"]
        paid = self.client.post(f"/api/payments/{payment_id}/simulate", json={"outcome": "paid"})
        self.assertEqual(paid.get_json()["payment"]["status"], "paid")

        # 4. The session happens (move it into the past), Tina logs 75 minutes.
        self.login_as("tutor")
        self.conn.execute("UPDATE requests SET session_date = ? WHERE id = ?", (last_open_day().isoformat(), request_id))
        logged = self.client.post(f"/api/requests/{request_id}/log", json={"minutes": 75, "notes": "Linked lists"})
        self.assertEqual(logged.status_code, 201)
        self.assertEqual(self.client.get("/api/hours").get_json()["summary"]["minutes"], 0)  # not yet confirmed

        # 5. The tutee confirms: now it counts.
        self.login_as("tutee")
        self.client.put(f"/api/requests/{request_id}/status", json={"status": "confirmed"})
        self.login_as("tutor")
        summary = self.client.get("/api/hours").get_json()["summary"]
        self.assertEqual((summary["minutes"], summary["display"]), (75, "1 h 15 min"))
        actions = [r[0] for r in self.conn.execute("SELECT action FROM audit_log ORDER BY id")]
        self.assertEqual(actions, ["request.create", "request.scheduled", "payment.start", "payment.paid", "request.logged", "request.confirmed"])

    def test_tutee_disputes_logged_hours(self):
        request_id = self.insert_request("logged", day=last_open_day())
        self.login_as("tutee")
        response = self.client.put(f"/api/requests/{request_id}/status", json={"status": "disputed", "note": "We only met for 30 minutes"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.status_of(request_id), "disputed")
        notice = self.conn.execute("SELECT to_email, subject FROM outbox").fetchone()
        self.assertEqual(notice[0], "tina@test.example")
        self.assertIn("disputed", notice[1].lower())

    def test_coordinator_resolves_disputes(self):
        request_id = self.insert_request("disputed", day=last_open_day())
        self.login_as("coordinator")
        response = self.client.put(f"/api/requests/{request_id}/status", json={"status": "voided", "note": "Session was 30 min"})
        self.assertEqual(response.status_code, 200)
        counted = self.conn.execute("SELECT counted FROM session_logs WHERE request_id = ?", (request_id,)).fetchone()[0]
        self.assertEqual(counted, 0)


class BookingRuleTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.login_as("tutee")

    def test_tutor_cannot_be_double_booked(self):
        self.insert_request("scheduled", tutee=self.tutee2, start=9 * 60 + 30)
        response = self.client.post("/api/requests", json=self.request_body())
        self.assertError(response, 409, "booked")
        self.assertIn("already booked", response.get_json()["fields"]["start_time"])  # shown under Start

    def test_back_to_back_sessions_are_fine(self):
        self.insert_request("scheduled", tutee=self.tutee2, start=10 * 60)
        self.assertEqual(self.client.post("/api/requests", json=self.request_body(start_time="09:00")).status_code, 201)

    def test_tutee_cannot_be_in_two_sessions_at_once(self):
        self.insert_request("pending", tutor=self.tutor2, subject=self.cc101, start=9 * 60)
        response = self.client.post("/api/requests", json=self.request_body())
        self.assertError(response, 409, "already have a session")
        self.assertIn("already have a session", response.get_json()["fields"]["start_time"])

    def test_search_says_at_once_when_you_already_have_a_session_then(self):
        self.insert_request("pending", tutor=self.tutor2, subject=self.cc101, start=9 * 60)
        params = {"subject_id": self.cc103, "session_date": next_open_day().isoformat(), "start_time": "09:30", "duration_minutes": 60}
        response = self.client.get("/api/matches", query_string=params)
        self.assertError(response, 409, "already have a session")
        self.assertIn("start_time", response.get_json()["fields"])

    def test_cancelled_requests_free_the_slot(self):
        self.insert_request("cancelled", tutee=self.tutee2, start=9 * 60)
        self.assertEqual(self.client.post("/api/requests", json=self.request_body()).status_code, 201)

    def test_tutor_not_qualified_for_the_subject(self):
        response = self.client.post("/api/requests", json=self.request_body(tutor_id=self.tutor2, start_time="14:00"))
        self.assertError(response, 409, "isn't available")
        self.assertIn("start_time", response.get_json()["fields"])

    def test_past_sunday_and_far_future_dates(self):
        yesterday = (today() - timedelta(days=1)).isoformat()
        self.assertIn("passed", self.assertError(self.client.post("/api/requests", json=self.request_body(session_date=yesterday)), 400)["fields"]["session_date"])
        sunday = today() + timedelta(days=(6 - today().weekday()) % 7 or 7)
        self.assertIn("Sunday", self.assertError(self.client.post("/api/requests", json=self.request_body(session_date=sunday.isoformat())), 400)["fields"]["session_date"])
        far = (today() + timedelta(days=61)).isoformat()
        self.assertIn("60 days", self.assertError(self.client.post("/api/requests", json=self.request_body(session_date=far)), 400)["fields"]["session_date"])

    def test_campus_hours_boundaries(self):
        self.assertError(self.client.post("/api/requests", json=self.request_body(start_time="06:45")), 400)
        self.assertError(self.client.post("/api/requests", json=self.request_body(start_time="18:30")), 400)  # would end 19:30

    def test_duration_boundaries(self):
        for minutes, status in ((15, 400), (30, None), (180, None), (195, 400), (50, 400)):
            response = self.client.post("/api/requests", json=self.request_body(duration_minutes=minutes, start_time="08:00", session_date=next_open_day(minutes % 7 + 2).isoformat()))
            if status:
                self.assertError(response, status)
            else:
                self.assertIn(response.status_code, (201, 409), minutes)  # valid length (409 only if that day is taken)

    def test_topic_is_required_and_capped(self):
        body = self.assertError(self.client.post("/api/requests", json=self.request_body(topic="hi")), 400)
        self.assertIn("topic", body["fields"])
        self.assertError(self.client.post("/api/requests", json=self.request_body(topic="x" * 201)), 400)


class EditDeleteTests(AppTestCase):
    def test_tutee_edits_a_pending_request(self):
        request_id = self.insert_request("pending")
        self.login_as("tutee")
        response = self.client.put(f"/api/requests/{request_id}", json={"start_time": "11:00", "topic": "Stacks and queues instead"})
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(response.get_json()["request"]["start_minute"], 660)
        self.assertEqual(response.get_json()["request"]["topic"], "Stacks and queues instead")

    def test_edit_cannot_move_into_a_clash(self):
        request_id = self.insert_request("pending")
        self.insert_request("scheduled", tutee=self.tutee2, start=11 * 60)
        self.login_as("tutee")
        self.assertError(self.client.put(f"/api/requests/{request_id}", json={"start_time": "11:00"}), 409)

    def test_cannot_edit_or_delete_once_answered(self):
        request_id = self.insert_request("scheduled")
        self.login_as("tutee")
        self.assertError(self.client.put(f"/api/requests/{request_id}", json={"topic": "Something else"}), 409)
        self.assertError(self.client.delete(f"/api/requests/{request_id}"), 409, "cancel it instead")

    def test_delete_pending_request(self):
        request_id = self.insert_request("pending")
        self.login_as("tutee")
        self.assertEqual(self.client.delete(f"/api/requests/{request_id}").status_code, 204)
        self.assertIsNone(self.conn.execute("SELECT id FROM requests WHERE id = ?", (request_id,)).fetchone())
        self.assertError(self.client.delete(f"/api/requests/{request_id}"), 404)

    def test_other_tutees_requests_are_invisible(self):
        request_id = self.insert_request("pending")
        self.login_as("tutee2")
        self.assertError(self.client.get(f"/api/requests/{request_id}"), 404)
        self.assertError(self.client.delete(f"/api/requests/{request_id}"), 404)
        self.assertEqual(self.client.get("/api/requests").get_json()["requests"], [])


class LoggingHoursTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.login_as("tutor")

    def test_cannot_log_before_the_session_starts(self):
        request_id = self.insert_request("scheduled")
        self.assertError(self.client.post(f"/api/requests/{request_id}/log", json={"minutes": 60}), 409, "started")

    def test_minutes_boundaries(self):
        request_id = self.insert_request("scheduled", day=last_open_day(), duration=60)
        self.assertError(self.client.post(f"/api/requests/{request_id}/log", json={"minutes": 10}), 400)
        self.assertError(self.client.post(f"/api/requests/{request_id}/log", json={"minutes": 125}), 400)  # plan + 60 is the most
        self.assertEqual(self.client.post(f"/api/requests/{request_id}/log", json={"minutes": 120}).status_code, 201)

    def test_cannot_log_twice(self):
        request_id = self.insert_request("scheduled", day=last_open_day())
        self.client.post(f"/api/requests/{request_id}/log", json={"minutes": 60})
        self.assertError(self.client.post(f"/api/requests/{request_id}/log", json={"minutes": 60}), 409)

    def test_logging_through_the_status_route_is_refused(self):
        request_id = self.insert_request("scheduled", day=last_open_day())
        self.assertError(self.client.put(f"/api/requests/{request_id}/status", json={"status": "logged"}), 400, "log-hours")

    def test_decline_needs_a_reason(self):
        request_id = self.insert_request("pending")
        body = self.assertError(self.client.put(f"/api/requests/{request_id}/status", json={"status": "declined"}), 400)
        self.assertIn("note", body["fields"])
        self.assertEqual(self.client.put(f"/api/requests/{request_id}/status", json={"status": "declined", "note": "Exam that day"}).status_code, 200)

    def test_cannot_accept_a_session_that_already_started(self):
        request_id = self.insert_request("pending", day=last_open_day())
        self.assertError(self.client.put(f"/api/requests/{request_id}/status", json={"status": "scheduled"}), 409, "passed")

    def test_no_show_only_after_start(self):
        future = self.insert_request("scheduled")
        self.assertError(self.client.put(f"/api/requests/{future}/status", json={"status": "no_show"}), 409)
        past = self.insert_request("scheduled", day=last_open_day(), start=13 * 60)
        self.assertEqual(self.client.put(f"/api/requests/{past}/status", json={"status": "no_show"}).status_code, 200)
