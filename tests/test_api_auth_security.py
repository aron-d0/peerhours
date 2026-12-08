"""Sign-up, log-in, roles, security headers and the single error format."""

from unittest import mock

from tests.helpers import AppTestCase

from services import users


class RegisterTests(AppTestCase):
    def body(self, **changes):
        data = {"full_name": "Carla Dizon", "email": "carla@test.example", "password": "longenough1", "role": "tutee",
                "program": "BS Nursing", "year_level": 1}
        data.update(changes)
        return data

    def test_new_user_can_sign_up_and_is_logged_in(self):
        response = self.client.post("/api/auth/register", json=self.body())
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()["redirect"], "/tutee")
        me = self.client.get("/api/auth/me").get_json()["user"]
        self.assertEqual(me["email"], "carla@test.example")
        stored = self.conn.execute("SELECT password_hash FROM users WHERE email = ?", ("carla@test.example",)).fetchone()[0]
        self.assertNotIn("longenough1", stored)

    def test_validation_lists_every_bad_field(self):
        body = self.assertError(self.client.post("/api/auth/register", json=self.body(full_name="", email="nope", password="short", year_level=9)), 400)
        self.assertEqual(set(body["fields"]), {"full_name", "email", "password", "year_level"})

    def test_password_length_boundaries(self):
        self.assertError(self.client.post("/api/auth/register", json=self.body(password="x" * 7)), 400)
        self.assertEqual(self.client.post("/api/auth/register", json=self.body(password="x" * 8)).status_code, 201)

    def test_cannot_self_register_as_coordinator(self):
        body = self.assertError(self.client.post("/api/auth/register", json=self.body(role="coordinator")), 400)
        self.assertIn("role", body["fields"])

    def test_duplicate_email_is_a_conflict_ignoring_case(self):
        self.assertError(self.client.post("/api/auth/register", json=self.body(email="ANA@test.example")), 409, "already exists")

    def test_invisible_characters_are_stripped_from_names(self):
        self.client.post("/api/auth/register", json=self.body(full_name="Carla​  Dizon"))
        name = self.conn.execute("SELECT full_name FROM users WHERE email = 'carla@test.example'").fetchone()[0]
        self.assertEqual(name, "Carla Dizon")

    def test_sql_in_a_name_is_stored_as_text(self):
        self.assertError(self.client.post("/api/auth/register", json=self.body(full_name="x'); DROP TABLE users;--")), 400)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM users").fetchone()[0], 5)


class LoginTests(AppTestCase):
    def test_login_and_logout(self):
        response = self.client.post("/api/auth/login", json={"email": "TINA@test.example", "password": "secret123"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["redirect"], "/tutor")
        self.assertEqual(self.client.post("/api/auth/logout").status_code, 204)
        self.assertError(self.client.get("/api/auth/me"), 401)

    def test_wrong_password_and_unknown_email_get_the_same_message(self):
        a = self.assertError(self.client.post("/api/auth/login", json={"email": "ana@test.example", "password": "nope-nope"}), 401)
        b = self.assertError(self.client.post("/api/auth/login", json={"email": "ghost@test.example", "password": "nope-nope"}), 401)
        self.assertEqual(a["error"], b["error"])

    def test_too_many_failures_are_throttled(self):
        for _ in range(users.MAX_FAILED_LOGINS):
            self.client.post("/api/auth/login", json={"email": "ana@test.example", "password": "wrong-one"})
        self.assertError(self.client.post("/api/auth/login", json={"email": "ana@test.example", "password": "secret123"}), 429)

    def test_deactivated_account_cannot_log_in_and_is_logged_out(self):
        self.login_as("tutee")
        self.conn.execute("UPDATE users SET is_active = 0 WHERE id = ?", (self.tutee,))
        self.assertError(self.client.get("/api/requests"), 401)
        self.assertError(self.client.post("/api/auth/login", json={"email": "ana@test.example", "password": "secret123"}), 401, "deactivated")

    def test_missing_fields(self):
        self.assertError(self.client.post("/api/auth/login", json={}), 400)


class RoleAndPageTests(AppTestCase):
    def test_pages_redirect_visitors_to_login(self):
        response = self.client.get("/tutor")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login?next=/tutor", response.headers["Location"])

    def test_pages_send_other_roles_to_their_own_home(self):
        self.login_as("tutee")
        self.assertEqual(self.client.get("/coordinator").headers["Location"], "/tutee")
        self.assertEqual(self.client.get("/app").headers["Location"], "/tutee")
        self.assertEqual(self.client.get("/tutee").status_code, 200)

    def test_api_role_checks(self):
        self.assertError(self.client.get("/api/requests"), 401)
        self.login_as("tutee")
        self.assertError(self.client.get("/api/users"), 403)
        self.assertError(self.client.post("/api/subjects", json={"code": "X1", "title": "Xyz"}), 403)

    def test_public_pages(self):
        for path in ("/", "/login", "/register", "/subjects", "/pipeline", "/compare", "/architecture"):
            with self.client.get(path) as response:  # closes file responses such as /architecture
                self.assertEqual(response.status_code, 200, path)

    def test_login_next_parameter_only_allows_local_paths(self):
        self.assertIn('data-next=""', self.client.get("/login?next=//evil.example").get_data(as_text=True))
        self.assertIn('data-next="/tutor"', self.client.get("/login?next=/tutor").get_data(as_text=True))


class SecurityAndErrorFormatTests(AppTestCase):
    def test_security_headers(self):
        headers = self.client.get("/").headers
        self.assertIn("default-src 'self'", headers["Content-Security-Policy"])
        self.assertNotIn("unsafe-inline", headers["Content-Security-Policy"])
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(headers["X-Frame-Options"], "DENY")
        self.assertEqual(self.client.get("/api/subjects").headers["Cache-Control"], "no-store")

    def test_unknown_api_path_is_json_404(self):
        self.assertError(self.client.get("/api/does-not-exist"), 404, "no api endpoint")

    def test_unknown_page_is_an_html_404(self):
        response = self.client.get("/does-not-exist")
        self.assertEqual(response.status_code, 404)
        self.assertIn("text/html", response.content_type)

    def test_wrong_method_is_json_405(self):
        self.assertError(self.client.delete("/api/subjects"), 405)

    def test_body_that_is_not_json(self):
        response = self.client.post("/api/auth/login", data="email=x", content_type="application/x-www-form-urlencoded")
        self.assertError(response, 400, "json")

    def test_cross_site_writes_are_refused(self):
        response = self.client.post("/api/auth/login", json={"email": "ana@test.example", "password": "secret123"}, headers={"Origin": "https://evil.example"})
        self.assertError(response, 403, "cross-site")

    def test_unexpected_errors_become_a_plain_500(self):
        with mock.patch("routes.api.subjects.list_subjects", side_effect=RuntimeError("secret SQL detail")):
            with self.assertLogs("peerhours", level="ERROR") as logged:  # the details go to the server log...
                body = self.assertError(self.client.get("/api/subjects"), 500)
        self.assertIn("secret SQL detail", "\n".join(logged.output))
        self.assertNotIn("secret", body["error"])  # ...never to the visitor

    def test_health(self):
        self.assertEqual(self.client.get("/api/health").get_json()["status"], "ok")
