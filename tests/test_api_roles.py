"""One account, two roles: a tutee who also tutors (or a tutor who also gets help)."""

from db import init_schema
from tests.helpers import AppTestCase, next_open_day


class RoleTestCase(AppTestCase):
    def add_role(self, role):
        return self.client.post("/api/auth/me/roles", json={"role": role})

    def switch(self, role):
        return self.client.put("/api/auth/me/role", json={"role": role})

    def me(self):
        return self.client.get("/api/auth/me").get_json()["user"]


class AddAndSwitchRoleTests(RoleTestCase):
    def test_tutee_adds_tutor_role_then_switches_to_it(self):
        self.login_as("tutee")
        response = self.add_role("tutor")
        self.assertEqual(response.status_code, 201)
        user = response.get_json()["user"]
        self.assertEqual((user["roles"], user["role"], user["addable_role"]), (["tutee", "tutor"], "tutee", None))

        switched = self.switch("tutor")
        self.assertEqual(switched.status_code, 200)
        self.assertEqual(switched.get_json()["redirect"], "/tutor")
        self.assertEqual(self.me()["role"], "tutor")
        # Acting as a tutor: tutor tools open, tutee-only ones don't.
        self.assertEqual(self.client.get("/api/hours").status_code, 200)
        self.assertError(self.client.get("/api/matches"), 403)
        self.assertEqual(self.switch("tutee").status_code, 200)
        self.assertEqual(self.client.get("/api/matches", query_string={"subject_id": self.cc101}).status_code, 400)  # allowed again (just incomplete)

    def test_header_shows_a_switch_only_for_two_role_accounts(self):
        self.login_as("tutee")
        page = self.client.get("/tutee").get_data(as_text=True)
        self.assertNotIn("data-switch-role", page)
        self.assertIn('data-add-role="tutor"', page)
        self.add_role("tutor")
        page = self.client.get("/tutee").get_data(as_text=True)
        self.assertIn('data-switch-role="tutor"', page)
        self.assertNotIn("data-add-role", page)

    def test_log_in_lands_on_the_role_used_last(self):
        self.login_as("tutee")
        self.add_role("tutor")
        self.switch("tutor")
        self.assertEqual(self.login_as("tutee").get_json()["redirect"], "/tutor")
        self.switch("tutee")
        self.assertEqual(self.login_as("tutee").get_json()["redirect"], "/tutee")

    def test_tutor_can_add_the_tutee_role(self):
        self.login_as("tutor")
        self.assertEqual(self.add_role("tutee").get_json()["user"]["roles"], ["tutee", "tutor"])

    def test_signing_up_again_with_the_same_email_points_to_adding_the_role(self):
        body = {"full_name": "Ana Reyes", "email": "ana@test.example", "password": "another123", "role": "tutor", "program": "BSIT", "year_level": 2}
        response = self.client.post("/api/auth/register", json=body)
        self.assertError(response, 409, "also tutor")
        self.assertIn("Log in", response.get_json()["fields"]["email"])

    def test_what_is_refused(self):
        self.assertError(self.add_role("tutor"), 401)  # not logged in
        self.login_as("tutee")
        self.assertError(self.add_role("coordinator"), 400)
        self.assertError(self.add_role("tutee"), 400)  # the role you already use
        self.assertError(self.switch("tutor"), 403)  # not held yet
        self.assertError(self.switch("admin"), 400)
        self.add_role("tutor")
        self.assertError(self.add_role("tutor"), 409)  # already held
        self.login_as("coordinator")
        self.assertError(self.add_role("tutor"), 403)

    def test_coordinator_sees_both_roles_and_counts_them_once_each(self):
        self.login_as("tutee")
        self.add_role("tutor")
        self.login_as("coordinator")
        data = self.client.get("/api/users", query_string={"role": "tutor"}).get_json()
        ana = next(u for u in data["users"] if u["email"] == "ana@test.example")
        self.assertEqual(ana["roles"], ["tutee", "tutor"])
        self.assertEqual((data["counts"]["tutee"], data["counts"]["tutor"]), (2, 3))

    def test_older_databases_get_each_account_its_role(self):
        self.conn.execute("DELETE FROM user_roles")
        init_schema(self.conn)
        held = dict(self.conn.execute("SELECT user_id, role FROM user_roles").fetchall())
        self.assertEqual((held[self.tutee], held[self.tutor], held[self.coord]), ("tutee", "tutor", "coordinator"))


class SafetyRuleTests(RoleTestCase):
    """Tina tutors and now also gets help; she must never meet herself or be in two places."""

    def setUp(self):
        super().setUp()
        self.day = next_open_day()
        self.login_as("tutor")
        self.add_role("tutee")
        self.switch("tutee")

    def test_you_are_never_matched_with_yourself(self):
        # Tina tutors Data Structures, which covers Programming 1, and is free at 14:00.
        params = {"subject_id": self.cc101, "session_date": self.day.isoformat(), "start_time": "14:00", "duration_minutes": 60}
        names = [m["tutor"]["full_name"] for m in self.client.get("/api/matches", query_string=params).get_json()["matches"]]
        self.assertEqual(names, ["Tom Lim"])
        response = self.client.post("/api/requests", json=self.request_body(tutor_id=self.tutor, subject_id=self.cc101, start_time="14:00"))
        self.assertError(response, 400)
        self.assertIn("yourself", response.get_json()["fields"]["tutor_id"])

    def test_you_cannot_get_help_while_you_are_tutoring(self):
        self.insert_request("scheduled", day=self.day, start=14 * 60, tutee=self.tutee, tutor=self.tutor)
        body = self.request_body(tutor_id=self.tutor2, subject_id=self.cc101, session_date=self.day.isoformat(), start_time="14:30")
        self.assertError(self.client.post("/api/requests", json=body), 409, "getting help or tutoring")

    def test_you_cannot_accept_a_session_while_you_are_getting_help(self):
        self.insert_request("scheduled", day=self.day, start=14 * 60, tutee=self.tutor, tutor=self.tutor2, subject=self.cc101)
        theirs = self.insert_request("pending", day=self.day, start=14 * 60 + 30, tutee=self.tutee, tutor=self.tutor)
        self.switch("tutor")
        response = self.client.put(f"/api/requests/{theirs}/status", json={"status": "scheduled"})
        self.assertError(response, 409, "overlaps")
        self.assertEqual(self.status_of(theirs), "pending")

    def test_a_tutor_busy_getting_help_is_left_out_of_other_matches(self):
        self.insert_request("pending", day=self.day, start=14 * 60, tutee=self.tutor, tutor=self.tutor2, subject=self.cc101)
        self.login_as("tutee2")

        def names(start):
            params = {"subject_id": self.cc103, "session_date": self.day.isoformat(), "start_time": start, "duration_minutes": 60}
            return [m["tutor"]["full_name"] for m in self.client.get("/api/matches", query_string=params).get_json()["matches"]]

        self.assertEqual(names("14:00"), [])  # Tina is in her own session then
        self.assertEqual(names("16:00"), ["Tina Santos"])
