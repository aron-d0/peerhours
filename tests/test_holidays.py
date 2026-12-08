"""The Nager.Date holiday service. The real API is never called: requests.get is patched."""

import unittest
from datetime import date
from unittest import mock

import requests

from tests.helpers import AppTestCase

from errors import HolidayServiceError
from services import holidays

SAMPLE = [
    {"date": "2027-01-01", "localName": "Bagong Taon", "name": "New Year's Day"},
    {"date": "2027-03-25", "localName": "Huwebes Santo", "name": "Maundy Thursday"},
]


def fake_response(payload=None, status=200, bad_json=False):
    response = mock.Mock()
    response.status_code = status
    if status >= 400:
        response.raise_for_status.side_effect = requests.HTTPError(f"{status} error")
    else:
        response.raise_for_status.return_value = None
    if bad_json:
        response.json.side_effect = ValueError("not json")
    else:
        response.json.return_value = payload
    return response


class HolidayServiceTests(unittest.TestCase):
    def setUp(self):
        holidays.clear_cache()

    @mock.patch("services.holidays.requests.get")
    def test_success_returns_local_names_and_uses_a_timeout(self, get):
        get.return_value = fake_response(SAMPLE)
        result = holidays.fetch_holidays(2027)
        self.assertEqual(result[1], {"date": "2027-03-25", "name": "Huwebes Santo"})
        url = get.call_args.args[0]
        self.assertTrue(url.endswith("/2027/PH"))
        self.assertIn("timeout", get.call_args.kwargs)

    @mock.patch("services.holidays.requests.get")
    def test_results_are_cached(self, get):
        get.return_value = fake_response(SAMPLE)
        holidays.fetch_holidays(2027)
        holidays.fetch_holidays(2027)
        self.assertEqual(get.call_count, 1)

    @mock.patch("services.holidays.requests.get", side_effect=requests.Timeout())
    def test_timeout_raises_holiday_service_error(self, _get):
        with self.assertRaises(HolidayServiceError) as caught:
            holidays.fetch_holidays(2027)
        self.assertIn("too long", str(caught.exception))

    @mock.patch("services.holidays.requests.get")
    def test_http_error_status_raises(self, get):
        get.return_value = fake_response(status=503)
        with self.assertRaises(HolidayServiceError):
            holidays.fetch_holidays(2027)

    @mock.patch("services.holidays.requests.get", side_effect=requests.ConnectionError())
    def test_connection_error_raises(self, _get):
        with self.assertRaises(HolidayServiceError):
            holidays.fetch_holidays(2027)

    @mock.patch("services.holidays.requests.get")
    def test_unreadable_or_unexpected_reply_raises(self, get):
        get.return_value = fake_response(bad_json=True)
        with self.assertRaises(HolidayServiceError):
            holidays.fetch_holidays(2027)
        holidays.clear_cache()
        get.return_value = fake_response({"not": "a list"})
        with self.assertRaises(HolidayServiceError):
            holidays.fetch_holidays(2027)

    @mock.patch("services.holidays.requests.get", side_effect=requests.ConnectionError())
    def test_does_not_retry_right_after_a_failure(self, get):
        for _ in range(3):
            with self.assertRaises(HolidayServiceError):
                holidays.fetch_holidays(2027)
        self.assertEqual(get.call_count, 1)

    @mock.patch("services.holidays.requests.get", side_effect=requests.Timeout())
    def test_holidays_for_falls_back_to_fixed_dates(self, _get):
        source, items = holidays.holidays_for(2027)
        self.assertEqual(source, "fallback")
        self.assertIn({"date": "2027-12-25", "name": "Christmas Day"}, items)

    @mock.patch("services.holidays.requests.get")
    def test_holiday_on(self, get):
        get.return_value = fake_response(SAMPLE)
        self.assertEqual(holidays.holiday_on(date(2027, 3, 25)), "Huwebes Santo")  # movable: only from the API
        self.assertIsNone(holidays.holiday_on(date(2027, 3, 24)))


class HolidayEndpointTests(AppTestCase):
    def test_endpoint_reports_the_fallback_with_a_friendly_message(self):
        # AppTestCase makes every API call fail.
        body = self.client.get("/api/holidays?year=2027").get_json()
        self.assertEqual(body["source"], "fallback")
        self.assertIn("unavailable", body["message"])
        self.assertTrue(body["holidays"])

    def test_endpoint_with_a_working_api(self):
        with mock.patch("services.holidays.requests.get", return_value=fake_response(SAMPLE)):
            holidays.clear_cache()
            body = self.client.get("/api/holidays?year=2027").get_json()
        self.assertEqual(body["source"], "api")
        self.assertIsNone(body["message"])
        self.assertEqual(len(body["holidays"]), 2)

    def test_year_out_of_range(self):
        self.assertError(self.client.get("/api/holidays?year=1800"), 400, "year")

    def test_booking_on_a_holiday_is_refused(self):
        self.login_as("tutee")
        christmas = date(date.today().year, 12, 25)
        if christmas <= date.today():
            christmas = date(date.today().year + 1, 12, 25)
        with mock.patch("services.requests_service.today", return_value=date(christmas.year, 12, 1)):
            body = self.assertError(self.client.post("/api/requests", json=self.request_body(session_date=christmas.isoformat())), 400)
        self.assertIn("Christmas", body["fields"]["session_date"])


if __name__ == "__main__":
    unittest.main()
