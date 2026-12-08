"""Small helpers (time, text cleaning, validation) and every custom exception."""

import unittest

from tests.helpers import AppTestCase  # noqa: F401  (sets up the test environment)

from errors import (
    ApiError,
    AuthenticationError,
    ConflictError,
    HolidayServiceError,
    NotFound,
    PeerHoursError,
    PermissionDenied,
    PipelineError,
    RateLimited,
    RowRejected,
    TransitionError,
    ValidationError,
)
from services.text import clean_payload, clean_text
from datetime import datetime, timezone
from unittest import mock

from services import timeutil
from services.timeutil import format_clock, format_duration, format_time, overlaps, parse_date, parse_time
from services.validation import Form


class TimeTests(unittest.TestCase):
    def test_parse_time(self):
        self.assertEqual(parse_time("13:30"), 810)
        self.assertEqual(parse_time("8:05"), 485)
        self.assertEqual(parse_time("00:00"), 0)  # boundary: midnight
        self.assertEqual(parse_time("23:59"), 1439)  # boundary: last minute
        for bad in ("24:00", "12:60", "noon", "", "1330", "13:3"):
            self.assertIsNone(parse_time(bad), bad)

    def test_formatting(self):
        self.assertEqual(format_time(810), "1:30 PM")
        self.assertEqual(format_time(0), "12:00 AM")
        self.assertEqual(format_time(720), "12:00 PM")
        self.assertEqual(format_clock(485), "08:05")
        self.assertEqual([format_duration(m) for m in (45, 60, 150)], ["45 min", "1 h", "2 h 30 min"])

    def test_today_is_manila_time_even_when_the_server_is_on_utc(self):
        # 22:55 UTC on Dec 8 is already 6:55 AM on Dec 9 in the Philippines.
        utc_evening = datetime(2026, 12, 8, 22, 55, tzinfo=timezone.utc)
        with mock.patch.object(timeutil, "datetime", wraps=datetime) as fake:
            fake.now.side_effect = lambda tz=None: utc_evening.astimezone(tz)
            self.assertEqual(str(timeutil.today()), "2026-12-09")
            self.assertEqual(timeutil.now_minute(), 6 * 60 + 55)
            self.assertEqual(timeutil.stamp(), "2026-12-09 06:55:00")

    def test_parse_date_rejects_impossible_dates(self):
        self.assertEqual(str(parse_date("2026-12-14")), "2026-12-14")
        self.assertIsNone(parse_date("2026-02-30"))
        self.assertIsNone(parse_date("14/12/2026"))

    def test_overlaps_is_exclusive_at_the_edges(self):
        self.assertTrue(overlaps(540, 600, 570, 630))
        self.assertFalse(overlaps(540, 600, 600, 660))


class TextTests(unittest.TestCase):
    def test_clean_text_removes_invisible_characters_and_extra_spaces(self):
        self.assertEqual(clean_text("  Ana​   Reyes‮ "), "Ana Reyes")
        self.assertEqual(clean_text("a\x00b"), "ab")
        self.assertEqual(clean_text("line 1\r\nline 2"), "line 1\nline 2")

    def test_clean_payload_skips_passwords_and_goes_into_lists(self):
        cleaned = clean_payload({"name": " x​ ", "password": " keep me ", "items": [" a ", {"b": " c "}], "n": 3})
        self.assertEqual(cleaned, {"name": "x", "password": " keep me ", "items": ["a", {"b": "c"}], "n": 3})


class FormTests(unittest.TestCase):
    def test_collects_one_message_per_field(self):
        form = Form({"email": "not-an-email", "year": "x"})
        form.email()
        form.integer("year", "Year", minimum=1, maximum=5)
        form.text("name", "Name")
        with self.assertRaises(ValidationError) as caught:
            form.check()
        self.assertEqual(set(caught.exception.fields), {"email", "year", "name"})

    def test_integer_rules(self):
        form = Form({"a": True, "b": 2.5, "c": 6, "d": 50, "e": "45"})
        self.assertIsNone(form.integer("a", "A", minimum=0, maximum=9))  # booleans aren't numbers here
        self.assertIsNone(form.integer("b", "B", minimum=0, maximum=9))
        form.integer("c", "C", minimum=1, maximum=5)
        form.integer("d", "D", minimum=30, maximum=180, step=15)
        self.assertEqual(form.integer("e", "E", minimum=15, maximum=60, step=15), 45)
        self.assertEqual(set(form.errors), {"a", "b", "c", "d"})

    def test_id_list_removes_duplicates_with_a_set(self):
        form = Form({"ids": [3, 1, 3]})
        self.assertEqual(form.id_list("ids", "IDs"), [1, 3])

    def test_non_object_body_is_rejected(self):
        with self.assertRaises(ValidationError):
            Form(["not", "a", "dict"])


class CustomExceptionTests(unittest.TestCase):
    def test_every_api_error_has_its_status_code(self):
        expected = {ValidationError: 400, AuthenticationError: 401, PermissionDenied: 403, NotFound: 404,
                    ConflictError: 409, RateLimited: 429}
        for error_class, status in expected.items():
            with self.assertRaises(error_class) as caught:
                raise error_class("message")
            self.assertEqual(caught.exception.status, status)
            self.assertEqual(caught.exception.to_dict(), {"error": "message"})

    def test_fields_are_included_when_present(self):
        error = ValidationError("Fix these.", {"email": "Required."})
        self.assertEqual(error.to_dict(), {"error": "Fix these.", "fields": {"email": "Required."}})

    def test_transition_error_is_a_conflict(self):
        with self.assertRaises(ConflictError) as caught:
            raise TransitionError("confirmed", "no_show")
        self.assertEqual(caught.exception.status, 409)
        self.assertIn("confirmed request can't be changed to no show", caught.exception.message)

    def test_holiday_service_error(self):
        with self.assertRaises(HolidayServiceError):
            raise HolidayServiceError("timed out")

    def test_pipeline_errors(self):
        with self.assertRaises(PipelineError):
            raise PipelineError("file missing")
        with self.assertRaises(PipelineError) as caught:  # RowRejected is a kind of PipelineError
            raise RowRejected(7, "bad date")
        self.assertEqual((caught.exception.row_number, caught.exception.reason), (7, "bad date"))
        self.assertEqual(str(caught.exception), "Row 7: bad date")

    def test_everything_shares_one_base_class(self):
        for error_class in (ApiError, HolidayServiceError, PipelineError, RowRejected, TransitionError):
            self.assertTrue(issubclass(error_class, PeerHoursError))


if __name__ == "__main__":
    unittest.main()
