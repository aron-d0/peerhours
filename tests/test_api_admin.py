"""Coordinator tools (subjects, users, hours, certificates, outbox) and tutor profiles."""

from tests.helpers import AppTestCase


class SubjectApiTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.login_as("coordinator")

    def test_create_read_update_delete(self):
        created = self.client.post("/api/subjects", json={"code": "cc 104", "title": "Information Management", "prerequisite_id": self.cc102})
        self.assertEqual(created.status_code, 201)
        subject = created.get_json()["subject"]
        self.assertEqual(subject["code"], "CC104")
        updated = self.client.put(f"/api/subjects/{subject['id']}", json={"code": "CC104", "title": "Info Management", "prerequisite_id": None})
        self.assertEqual(updated.get_json()["subject"]["title"], "Info Management")
        self.assertEqual(self.client.delete(f"/api/subjects/{subject['id']}").status_code, 204)
        self.assertError(self.client.get(f"/api/subjects/{subject['id']}"), 404)

    def test_list_includes_prerequisite_chain(self):
        subjects = {s["code"]: s for s in self.client.get("/api/subjects").get_json()["subjects"]}
        self.assertEqual(subjects["CC103"]["chain"], ["CC102", "CC101"])

    def test_duplicate_code_is_a_conflict(self):
        self.assertError(self.client.post("/api/subjects", json={"code": "cc101", "title": "Again"}), 409)

    def test_prerequisite_loop_is_refused(self):
        body = self.assertError(self.client.put(f"/api/subjects/{self.cc101}", json={"code": "CC101", "title": "Programming 1", "prerequisite_id": self.cc103}), 409)
        self.assertIn("loop", body["error"])

    def test_subject_used_by_sessions_cannot_be_deleted(self):
        self.insert_request("pending")
        self.assertError(self.client.delete(f"/api/subjects/{self.cc103}"), 409, "can't be deleted")

    def test_validation(self):
        body = self.assertError(self.client.post("/api/subjects", json={"code": "!", "title": ""}), 400)
        self.assertEqual(set(body["fields"]), {"code", "title"})
        self.assertError(self.client.post("/api/subjects", json={"code": "AB$1", "title": "Bad code"}), 400)
        self.assertError(self.client.post("/api/subjects", json={"code": "AB1", "title": "Missing prereq", "prerequisite_id": 999}), 404)


class UserAdminTests(AppTestCase):
    def test_list_filter_and_counts(self):
        self.login_as("coordinator")
        body = self.client.get("/api/users?role=tutor").get_json()
        self.assertEqual([u["full_name"] for u in body["users"]], ["Tina Santos", "Tom Lim"])
        self.assertEqual(body["counts"], {"coordinator": 1, "tutee": 2, "tutor": 2})
        self.assertEqual(len(self.client.get("/api/users?q=ana").get_json()["users"]), 1)
        self.assertError(self.client.get("/api/users?role=admin"), 400)

    def test_deactivate_and_reactivate(self):
        self.login_as("coordinator")
        response = self.client.put(f"/api/users/{self.tutor2}", json={"full_name": "Tom Lim", "program": "BSCS", "year_level": 3, "is_active": False})
        self.assertFalse(response.get_json()["user"]["is_active"])
        self.assertNotIn("Tom Lim", [t["full_name"] for t in self.client.get("/api/tutors").get_json()["tutors"]])

    def test_cannot_deactivate_yourself(self):
        self.login_as("coordinator")
        self.assertError(self.client.put(f"/api/users/{self.coord}", json={"full_name": "Cora Ramos", "is_active": False}), 409)


class AccountManagementTests(AppTestCase):
    """The coordinator edits any account's details and sets a new password."""

    def edit(self, user_id, **body):
        base = {"full_name": "Tom Lim", "email": "tom@test.example", "program": "BSCS", "year_level": 3, "is_active": True}
        base.update(body)
        return self.client.put(f"/api/users/{user_id}", json=base)

    def test_edit_name_email_program_and_year(self):
        self.login_as("coordinator")
        user = self.edit(self.tutor2, full_name="Tomas Lim", email="Tomas.Lim@Test.Example", program="BSIT", year_level=4).get_json()["user"]
        self.assertEqual((user["full_name"], user["email"], user["program"], user["year_level"]), ("Tomas Lim", "tomas.lim@test.example", "BSIT", 4))

    def test_new_password_works_at_once_and_logs_the_person_out_everywhere(self):
        their_browser = self.app.test_client()
        their_browser.post("/api/auth/login", json={"email": "tom@test.example", "password": "secret123"})
        self.assertEqual(their_browser.get("/api/auth/me").status_code, 200)

        self.login_as("coordinator")
        response = self.edit(self.tutor2, password="fresh-pass-1", password_confirm="fresh-pass-1")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("password", str(response.get_json()))
        self.assertEqual(their_browser.get("/api/auth/me").status_code, 401)  # the old log-in no longer works

        login = lambda password: self.app.test_client().post("/api/auth/login", json={"email": "tom@test.example", "password": password})
        self.assertEqual(login("secret123").status_code, 401)
        self.assertEqual(login("fresh-pass-1").status_code, 200)
        detail = self.conn.execute("SELECT detail FROM audit_log WHERE action = 'user.update' ORDER BY id DESC").fetchone()[0]
        self.assertIn('"password_changed": true', detail)
        self.assertNotIn("fresh-pass-1", detail)  # the log says THAT it changed, never what to

    def test_coordinator_changes_own_password_and_stays_logged_in(self):
        self.login_as("coordinator")
        body = {"full_name": "Cora Ramos", "email": "cora@test.example", "program": "Student Services", "is_active": True}
        response = self.client.put(f"/api/users/{self.coord}", json=dict(body, password="new-coord-pass", password_confirm="new-coord-pass"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)

    def test_blank_password_keeps_the_old_one(self):
        self.login_as("coordinator")
        self.assertEqual(self.edit(self.tutor2, full_name="Tom B. Lim", password="", password_confirm="").status_code, 200)
        self.assertEqual(self.app.test_client().post("/api/auth/login", json={"email": "tom@test.example", "password": "secret123"}).status_code, 200)

    def test_mismatched_missing_short_or_taken_values_are_refused(self):
        self.login_as("coordinator")
        fields = lambda **body: self.edit(self.tutor2, **body).get_json().get("fields", {})
        self.assertEqual(list(fields(password="fresh-pass-1", password_confirm="different1")), ["password_confirm"])
        self.assertEqual(list(fields(password_confirm="fresh-pass-1")), ["password"])
        self.assertIn("password", fields(password="short", password_confirm="short"))
        self.assertIn("email", fields(email="not-an-email"))
        taken = self.edit(self.tutor2, email="ana@test.example")
        self.assertError(taken, 409, "already uses")
        self.assertIn("email", taken.get_json()["fields"])

    def test_only_coordinators_manage_accounts(self):
        self.login_as("tutor2")
        self.assertError(self.edit(self.tutor2, full_name="Changed Name"), 403)


class HoursApiTests(AppTestCase):
    def test_hours_certificates_and_outbox(self):
        for _ in range(21):  # 21 confirmed hours
            self.conn.execute("INSERT INTO session_logs (tutor_id, session_date, minutes, counted, source) VALUES (?, '2026-09-01', 60, 1, 'paper')", (self.tutor,))
        self.conn.execute("INSERT INTO session_logs (tutor_id, session_date, minutes, counted) VALUES (?, '2026-09-02', 45, 0)", (self.tutor,))
        self.login_as("coordinator")
        tutors = {t["full_name"]: t for t in self.client.get("/api/hours").get_json()["tutors"]}
        self.assertEqual((tutors["Tina Santos"]["hours"], tutors["Tina Santos"]["pending_minutes"]), (21, 45))
        certificates = self.client.get("/api/certificates").get_json()["tutors"]
        self.assertEqual([t["full_name"] for t in certificates], ["Tina Santos"])  # Tom has no confirmed hours
        page = self.client.get(f"/certificate/{self.tutor}")
        self.assertEqual(page.status_code, 200)
        self.assertIn("21 hours 0 minutes", page.get_data(as_text=True))
        self.assertEqual(self.client.get(f"/certificate/{self.tutor2}").status_code, 404)  # no confirmed hours yet
        self.assertEqual(self.client.get("/api/outbox").status_code, 200)
        self.assertEqual(self.client.get("/api/audit").status_code, 200)

    def test_tutees_cannot_see_hours(self):
        self.login_as("tutee")
        self.assertError(self.client.get("/api/hours"), 403)


class TutorProfileTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.login_as("tutor")

    def body(self, **changes):
        data = {"bio": "Happy to help", "subject_ids": [self.cc103, self.math], "availability": [{"weekday": 0, "start": "08:00", "end": "10:00"}]}
        data.update(changes)
        return data

    def test_update_profile(self):
        tutor = self.client.put("/api/tutors/me", json=self.body()).get_json()["tutor"]
        self.assertEqual([s["code"] for s in tutor["subjects"]], ["CC103", "MATH101"])
        self.assertEqual(tutor["availability"][0]["label"], "8:00 AM–10:00 AM")

    def test_overlapping_blocks_are_refused(self):
        windows = [{"weekday": 1, "start": "08:00", "end": "10:00"}, {"weekday": 1, "start": "09:30", "end": "11:00"}]
        body = self.assertError(self.client.put("/api/tutors/me", json=self.body(availability=windows)), 400)
        self.assertIn("overlap", body["fields"]["availability"])

    def test_block_rules(self):
        for window, words in (
            ({"weekday": 6, "start": "08:00", "end": "10:00"}, "Monday to Saturday"),
            ({"weekday": 0, "start": "08:00", "end": "08:20"}, "30 minutes"),
            ({"weekday": 0, "start": "06:00", "end": "08:00"}, "campus hours"),
            ({"weekday": 0, "start": "8am", "end": "10:00"}, "like 13:00"),
        ):
            body = self.assertError(self.client.put("/api/tutors/me", json=self.body(availability=[window])), 400)
            self.assertIn(words, body["fields"]["availability"])

    def test_needs_at_least_one_existing_subject(self):
        self.assertIn("subject_ids", self.assertError(self.client.put("/api/tutors/me", json=self.body(subject_ids=[])), 400)["fields"])
        self.assertIn("subject_ids", self.assertError(self.client.put("/api/tutors/me", json=self.body(subject_ids=[999])), 400)["fields"])

    def test_only_tutors_edit_profiles(self):
        self.login_as("tutee")
        self.assertError(self.client.put("/api/tutors/me", json=self.body()), 403)


class SeedTests(AppTestCase):
    def test_seed_meets_the_sample_data_rules_and_can_run_twice(self):
        from scripts.seed import seed

        seed(self.conn, run_import=False)
        seed(self.conn, run_import=False)  # rerunnable
        roles = dict(self.conn.execute("SELECT role, COUNT(*) FROM users GROUP BY role").fetchall())
        self.assertTrue(all(count >= 20 for count in roles.values()), roles)
        for table in ("subjects", "tutor_subjects", "availability", "requests", "session_logs"):
            count = self.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            self.assertGreaterEqual(count, 20, table)
        # No tutor or tutee is double-booked in the sample data.
        clashes = self.conn.execute(
            """SELECT COUNT(*) FROM requests a JOIN requests b ON a.id < b.id AND a.session_date = b.session_date
                 AND (a.tutor_id = b.tutor_id OR a.tutee_id = b.tutee_id)
                 AND a.start_minute < b.start_minute + b.duration_minutes AND b.start_minute < a.start_minute + a.duration_minutes
                WHERE a.status IN ('pending','scheduled','logged','confirmed','disputed') AND b.status IN ('pending','scheduled','logged','confirmed','disputed')"""
        ).fetchone()[0]
        self.assertEqual(clashes, 0)

    def test_demo_log_ins_use_placeholder_names_no_one_else_has(self):
        from scripts.seed import DEMO_ACCOUNTS, seed

        seed(self.conn, run_import=False)
        for _role, name, email, *_rest in DEMO_ACCOUNTS:
            rows = self.conn.execute("SELECT email FROM users WHERE full_name = ?", (name,)).fetchall()
            self.assertEqual([row[0] for row in rows], [email], name)
        names = {name for _role, name, *_rest in DEMO_ACCOUNTS}
        self.assertEqual(names, {"Juan Dela Cruz", "Maria Santos", "Pedro Reyes"})
        self.assertTrue(self.conn.execute("SELECT password_hash FROM users LIMIT 1").fetchone()[0].startswith("scrypt:"))
        # Every e-mail uses the reserved test domain: no real person's address.
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM users WHERE email NOT LIKE '%@peerhours.test'").fetchone()[0], 0)
