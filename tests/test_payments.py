"""Prices and payments: who pays, when, how much, and what happens on cancel."""

import os
from unittest import mock

from tests.helpers import AppTestCase, last_open_day

from db import _add_missing_columns, connect, init_schema
from services import xendit
from services.pricing import price_for


class PricingTests(AppTestCase):
    def test_price_is_rate_times_length_rounded_to_the_peso(self):
        self.assertEqual(price_for(60, 150), 150)
        self.assertEqual(price_for(30, 150), 75)
        self.assertEqual(price_for(45, 150), 113)  # 112.5 rounds up
        self.assertEqual(price_for(180, 150), 450)
        self.assertEqual(price_for(75, 125), 156)  # 156.25

    def test_request_saves_its_price_and_an_edit_reprices_it(self):
        self.login_as("tutee")
        created = self.client.post("/api/requests", json=self.request_body(duration_minutes=90)).get_json()["request"]
        self.assertEqual((created["price"], created["price_label"]), (225, "₱225"))
        edited = self.client.put(f"/api/requests/{created['id']}", json={"duration_minutes": 45}).get_json()["request"]
        self.assertEqual(edited["price"], 113)

    def test_new_rate_applies_to_new_requests_only(self):
        self.login_as("tutee")
        first = self.client.post("/api/requests", json=self.request_body(start_time="09:00")).get_json()["request"]
        self.login_as("coordinator")
        response = self.client.put("/api/rate", json={"hourly_rate": 200})
        self.assertEqual(response.get_json()["hourly_rate"], 200)
        self.login_as("tutee")
        second = self.client.post("/api/requests", json=self.request_body(start_time="11:00")).get_json()["request"]
        self.assertEqual((first["price"], second["price"]), (150, 200))
        old = self.client.get(f"/api/requests/{first['id']}").get_json()["request"]
        self.assertEqual(old["price"], 150)

    def test_rate_rules(self):
        self.login_as("coordinator")
        body = self.assertError(self.client.put("/api/rate", json={"hourly_rate": 20}), 400)
        self.assertIn("hourly_rate", body["fields"])
        self.assertError(self.client.put("/api/rate", json={"hourly_rate": "lots"}), 400)
        self.login_as("tutee")
        self.assertError(self.client.put("/api/rate", json={"hourly_rate": 100}), 403)
        self.assertEqual(self.client.get("/api/rate").get_json()["hourly_rate"], 150)

    def test_rate_change_is_audited(self):
        self.login_as("coordinator")
        self.client.put("/api/rate", json={"hourly_rate": 180})
        row = self.conn.execute("SELECT detail FROM audit_log WHERE action = 'settings.rate'").fetchone()
        self.assertIn('"to": 180', row[0])


class PayingTests(AppTestCase):
    def start(self, request_id, body=None):
        return self.client.post(f"/api/requests/{request_id}/payments", json=body or {})

    def test_simulated_checkout_pays_the_saved_price(self):
        request_id = self.insert_request("scheduled", paid=False, duration=90)
        self.login_as("tutee")
        # Whatever the browser sends, the amount is the request's saved price.
        started = self.start(request_id, {"amount": 1}).get_json()
        self.assertEqual((started["amount"], started["mode"]), (225, "simulated"))
        self.assertEqual(started["checkout_url"], f"/pay/{started['payment_id']}")
        self.assertEqual(self.client.get(started["checkout_url"]).status_code, 200)
        paid = self.client.post(f"/api/payments/{started['payment_id']}/simulate", json={"outcome": "paid"}).get_json()["payment"]
        self.assertEqual((paid["status"], paid["amount"]), ("paid", 225))
        request = self.client.get(f"/api/requests/{request_id}").get_json()["request"]
        self.assertEqual((request["payment"], request["can_pay"]), ("paid", False))

    def test_failed_checkout_can_be_tried_again(self):
        request_id = self.insert_request("scheduled", paid=False)
        self.login_as("tutee")
        first = self.start(request_id).get_json()["payment_id"]
        self.client.post(f"/api/payments/{first}/simulate", json={"outcome": "failed"})
        self.assertEqual(self.payment_status(first), "failed")
        second = self.start(request_id).get_json()["payment_id"]
        self.client.post(f"/api/payments/{second}/simulate", json={"outcome": "paid"})
        self.assertEqual(self.payment_status(second), "paid")

    def test_a_new_checkout_replaces_an_unfinished_one(self):
        request_id = self.insert_request("scheduled", paid=False)
        self.login_as("tutee")
        first = self.start(request_id).get_json()["payment_id"]
        self.start(request_id)
        self.assertEqual(self.payment_status(first), "expired")
        self.assertError(self.client.post(f"/api/payments/{first}/simulate", json={"outcome": "paid"}), 409, "expired")

    def test_only_scheduled_unpaid_sessions_can_be_paid(self):
        pending = self.insert_request("pending")
        paid = self.insert_request("scheduled", start=11 * 60)
        self.login_as("tutee")
        self.assertError(self.start(pending), 409, "accepted")
        self.assertError(self.start(paid), 409, "already paid")

    def test_who_may_pay(self):
        request_id = self.insert_request("scheduled", paid=False)
        self.login_as("tutee2")
        self.assertError(self.start(request_id), 404)  # someone else's session doesn't exist for them
        self.login_as("tutor")
        self.assertError(self.start(request_id), 403)

    def test_bad_outcome(self):
        request_id = self.insert_request("scheduled", paid=False)
        self.login_as("tutee")
        payment_id = self.start(request_id).get_json()["payment_id"]
        self.assertError(self.client.post(f"/api/payments/{payment_id}/simulate", json={"outcome": "maybe"}), 400)

    def test_tutee_sees_what_to_pay(self):
        self.insert_request("scheduled", paid=False)
        self.insert_request("pending", start=13 * 60)
        self.login_as("tutee")
        rows = {r["status"]: r for r in self.client.get("/api/requests").get_json()["requests"]}
        self.assertEqual((rows["scheduled"]["payment"], rows["scheduled"]["can_pay"]), ("unpaid", True))
        self.assertIsNone(rows["pending"]["payment"])
        self.login_as("tutor")
        tutor_view = [r for r in self.client.get("/api/requests").get_json()["requests"] if r["status"] == "scheduled"][0]
        self.assertEqual((tutor_view["payment_label"], tutor_view["can_pay"]), ("Unpaid", False))


class PaymentAndLoggingTests(AppTestCase):
    def test_unpaid_session_cannot_be_logged(self):
        request_id = self.insert_request("scheduled", day=last_open_day(), paid=False)
        self.login_as("tutor")
        self.assertError(self.client.post(f"/api/requests/{request_id}/log", json={"minutes": 60}), 409, "hasn't paid")
        self.add_payment(request_id, "paid")
        self.assertEqual(self.client.post(f"/api/requests/{request_id}/log", json={"minutes": 60}).status_code, 201)

    def test_cancelling_a_paid_session_owes_a_refund(self):
        request_id = self.insert_request("scheduled")
        payment_id = self.conn.execute("SELECT id FROM payments WHERE request_id = ?", (request_id,)).fetchone()[0]
        self.login_as("tutor")
        self.client.put(f"/api/requests/{request_id}/status", json={"status": "cancelled"})
        self.assertEqual(self.payment_status(payment_id), "refund_due")

    def test_cancelling_closes_an_open_checkout(self):
        request_id = self.insert_request("scheduled", paid=False)
        self.login_as("tutee")
        payment_id = self.client.post(f"/api/requests/{request_id}/payments").get_json()["payment_id"]
        self.client.put(f"/api/requests/{request_id}/status", json={"status": "cancelled"})
        self.assertEqual(self.payment_status(payment_id), "expired")

    def test_no_show_keeps_the_payment(self):
        request_id = self.insert_request("scheduled", day=last_open_day())
        self.login_as("tutor")
        self.client.put(f"/api/requests/{request_id}/status", json={"status": "no_show"})
        status = self.conn.execute("SELECT status FROM payments WHERE request_id = ?", (request_id,)).fetchone()[0]
        self.assertEqual(status, "paid")

    def test_coordinator_marks_refunds_sent(self):
        request_id = self.insert_request("cancelled")
        payment_id = self.add_payment(request_id, "refund_due")
        self.login_as("tutee")
        self.assertError(self.client.put(f"/api/payments/{payment_id}/refunded"), 403)
        self.login_as("coordinator")
        overview = self.client.get("/api/payments").get_json()
        self.assertEqual([p["id"] for p in overview["refunds"]], [payment_id])
        self.assertEqual(overview["refund_due_label"], "₱150")
        done = self.client.put(f"/api/payments/{payment_id}/refunded")
        self.assertEqual(done.get_json()["payment"]["status"], "refunded")
        self.assertError(self.client.put(f"/api/payments/{payment_id}/refunded"), 409)
        notice = self.conn.execute("SELECT subject FROM outbox ORDER BY id DESC").fetchone()[0]
        self.assertTrue(notice.startswith("Refund sent"))
        self.assertEqual(self.client.get("/api/payments").get_json()["refunds"], [])

    def test_overview_counts_this_months_payments(self):
        from services.timeutil import stamp

        first = self.insert_request("scheduled")
        self.insert_request("scheduled", start=13 * 60, duration=120)
        self.conn.execute("UPDATE payments SET paid_at = ?", (stamp(),))
        self.conn.execute("UPDATE payments SET paid_at = '2020-01-05 10:00:00' WHERE request_id = ?", (first,))
        self.login_as("coordinator")
        overview = self.client.get("/api/payments").get_json()
        self.assertEqual((overview["collected"], overview["sessions"], overview["collected_label"]), (300, 1, "₱300"))
        self.assertEqual(len(overview["recent"]), 2)


@mock.patch.dict(os.environ, {"XENDIT_SECRET_KEY": "xnd_development_test_only"})
class XenditModeTests(AppTestCase):
    """With a key set, checkouts go to Xendit and the simulated page is off."""

    def setUp(self):
        super().setUp()
        self.request_id = self.insert_request("scheduled", paid=False)
        self.login_as("tutee")

    def start_with_xendit(self):
        invoice = {"id": "inv_123", "url": "https://checkout-staging.xendit.co/web/inv_123", "status": "PENDING"}
        with mock.patch("services.xendit.create_invoice", return_value=invoice) as create:
            body = self.client.post(f"/api/requests/{self.request_id}/payments").get_json()
        return body, create

    def test_checkout_is_xendits_page_and_the_return_address_is_ours(self):
        body, create = self.start_with_xendit()
        self.assertEqual((body["mode"], body["checkout_url"]), ("xendit", "https://checkout-staging.xendit.co/web/inv_123"))
        sent = create.call_args.kwargs
        self.assertEqual(sent["amount"], 150)
        self.assertTrue(sent["success_url"].endswith(f"/tutee?payment={body['payment_id']}"))
        self.assertIn("TEST MODE", sent["description"])

    def test_simulated_checkout_is_switched_off(self):
        body, _ = self.start_with_xendit()
        self.assertError(self.client.post(f"/api/payments/{body['payment_id']}/simulate", json={"outcome": "paid"}), 404)
        self.assertEqual(self.client.get(f"/pay/{body['payment_id']}").status_code, 404)

    def test_return_checks_xendit_and_marks_it_paid_once(self):
        body, _ = self.start_with_xendit()
        answer = {"status": "PAID", "amount": 150, "channel": "GCASH", "paid_at": "2026-12-20T02:00:00Z"}
        with mock.patch("services.xendit.get_invoice", return_value=answer) as ask:
            first = self.client.post(f"/api/payments/{body['payment_id']}/sync").get_json()["payment"]
            second = self.client.post(f"/api/payments/{body['payment_id']}/sync").get_json()["payment"]
        self.assertEqual((first["status"], first["channel"]), ("paid", "GCASH"))
        self.assertEqual(second["status"], "paid")
        self.assertEqual(ask.call_count, 1)  # once paid, there's nothing left to ask
        paid_rows = self.conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'payment.paid'").fetchone()[0]
        self.assertEqual(paid_rows, 1)

    def test_a_different_amount_is_not_accepted(self):
        body, _ = self.start_with_xendit()
        with mock.patch("services.xendit.get_invoice", return_value={"status": "PAID", "amount": 1, "channel": "GCASH", "paid_at": None}):
            payment = self.client.post(f"/api/payments/{body['payment_id']}/sync").get_json()["payment"]
        self.assertEqual(payment["status"], "pending")

    def test_expired_invoice(self):
        body, _ = self.start_with_xendit()
        with mock.patch("services.xendit.get_invoice", return_value={"status": "EXPIRED", "amount": 150, "channel": None, "paid_at": None}):
            payment = self.client.post(f"/api/payments/{body['payment_id']}/sync").get_json()["payment"]
        self.assertEqual(payment["status"], "expired")

    def test_paid_after_the_session_was_cancelled_becomes_a_refund(self):
        body, _ = self.start_with_xendit()
        self.conn.execute("UPDATE requests SET status = 'cancelled' WHERE id = ?", (self.request_id,))
        with mock.patch("services.xendit.get_invoice", return_value={"status": "SETTLED", "amount": 150, "channel": "PAYMAYA", "paid_at": None}):
            payment = self.client.post(f"/api/payments/{body['payment_id']}/sync").get_json()["payment"]
        self.assertEqual(payment["status"], "refund_due")

    def test_provider_down_is_a_502_and_the_attempt_is_marked_failed(self):
        with mock.patch("services.xendit.requests.request", side_effect=xendit.requests.ConnectionError("down")):
            response = self.client.post(f"/api/requests/{self.request_id}/payments")
        self.assertError(response, 502, "didn't respond")
        status = self.conn.execute("SELECT status FROM payments WHERE request_id = ?", (self.request_id,)).fetchone()[0]
        self.assertEqual(status, "failed")

    def test_someone_elses_payment_cant_be_checked(self):
        body, _ = self.start_with_xendit()
        self.login_as("tutee2")
        self.assertError(self.client.post(f"/api/payments/{body['payment_id']}/sync"), 404)


class OldDatabaseTests(AppTestCase):
    def test_requests_made_before_prices_get_one(self):
        path = os.path.join(self.tmp, "old.db")
        conn = connect(path)
        conn.executescript(
            """CREATE TABLE requests (id INTEGER PRIMARY KEY, tutee_id INTEGER, tutor_id INTEGER, subject_id INTEGER, topic TEXT,
                   session_date TEXT, start_minute INTEGER, duration_minutes INTEGER, status TEXT, status_note TEXT DEFAULT '',
                   match_score INTEGER, created_at TEXT, updated_at TEXT);
               INSERT INTO requests (id, duration_minutes, status) VALUES (1, 90, 'confirmed');"""
        )
        _add_missing_columns(conn)
        self.assertEqual(conn.execute("SELECT price FROM requests WHERE id = 1").fetchone()[0], 225)
        _add_missing_columns(conn)  # running again changes nothing
        conn.close()

    def test_fresh_database_still_builds(self):
        conn = connect(os.path.join(self.tmp, "fresh.db"))
        init_schema(conn)
        columns = {row[1] for row in conn.execute("PRAGMA table_info(requests)")}
        self.assertIn("price", columns)
        conn.close()
