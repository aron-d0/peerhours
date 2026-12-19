"""The general calendar: free times, holidays, closed days, filters and sessions."""

from datetime import timedelta

from tests.helpers import AppTestCase, next_open_day

from services import holidays
from services.calendar import free_intervals
from services.timeutil import today


def monday_of(day):
    return day - timedelta(days=day.weekday())


class FreeIntervalTests(AppTestCase):
    def test_busy_time_is_cut_out(self):
        self.assertEqual(free_intervals([(480, 1020)], [(540, 600)]), [(480, 540), (600, 1020)])

    def test_pieces_too_short_to_book_are_dropped(self):
        # 8:00-8:20 is left over: shorter than the 30-minute minimum.
        self.assertEqual(free_intervals([(480, 600)], [(500, 600)]), [])

    def test_back_to_back_sessions_leave_no_gap(self):
        self.assertEqual(free_intervals([(480, 720)], [(480, 540), (540, 600)]), [(600, 720)])

    def test_opening_time_trims_the_start(self):
        self.assertEqual(free_intervals([(480, 720)], [], open_from=600), [(600, 720)])

    def test_several_windows_and_no_busy(self):
        self.assertEqual(free_intervals([(780, 900), (480, 540)], []), [(480, 540), (780, 900)])


class CalendarApiTests(AppTestCase):
    def week(self, day=None, **params):
        start = monday_of(day or next_open_day())
        query = {"view": "week", "from": start.isoformat(), "to": (start + timedelta(days=6)).isoformat()}
        query.update(params)
        return self.client.get("/api/calendar", query_string=query)

    def slot(self, data, day, minute):
        return next((s for s in data["slots"] if s["date"] == day.isoformat() and s["start_minute"] == minute), None)

    def names(self, slot):
        return sorted(t["full_name"] for t in slot["tutors"]) if slot else []

    def test_free_tutors_per_slot(self):
        self.login_as("tutee")
        day = next_open_day()
        data = self.week(day).get_json()
        self.assertEqual(self.names(self.slot(data, day, 9 * 60)), ["Tina Santos"])  # Tom starts at 13:00
        self.assertEqual(self.names(self.slot(data, day, 14 * 60)), ["Tina Santos", "Tom Lim"])
        self.assertIsNone(self.slot(data, day, 17 * 60))  # both are done by 17:00
        tina = next(t for t in self.slot(data, day, 9 * 60)["tutors"])
        self.assertEqual(tina["free_until_label"], "5:00 PM")

    def test_booked_time_is_not_offered(self):
        day = next_open_day()
        self.insert_request("scheduled", day=day, start=9 * 60, duration=60, tutee=self.tutee2)
        self.login_as("tutee")
        data = self.week(day).get_json()
        self.assertEqual(self.names(self.slot(data, day, 9 * 60)), [])
        self.assertEqual(self.names(self.slot(data, day, 9 * 60 + 30)), [])
        self.assertEqual(self.names(self.slot(data, day, 10 * 60)), ["Tina Santos"])
        self.assertEqual(self.slot(data, day, 8 * 60)["tutors"][0]["free_until_label"], "9:00 AM")

    def test_a_tutees_own_session_hides_that_time(self):
        day = next_open_day()
        self.insert_request("scheduled", day=day, start=14 * 60, duration=60, tutor=self.tutor2, subject=self.cc101)
        self.login_as("tutee")
        self.assertIsNone(self.slot(self.week(day).get_json(), day, 14 * 60))  # Ana is busy then, so nobody is offered
        self.login_as("tutee2")
        self.assertEqual(self.names(self.slot(self.week(day).get_json(), day, 14 * 60)), ["Tina Santos"])  # Tom is booked

    def test_cancelled_sessions_free_the_time_again(self):
        day = next_open_day()
        self.insert_request("cancelled", day=day, start=9 * 60)
        self.login_as("tutee2")
        self.assertEqual(self.names(self.slot(self.week(day).get_json(), day, 9 * 60)), ["Tina Santos"])

    def test_sunday_and_holidays_are_closed(self):
        self.login_as("tutee")
        day = next_open_day()
        data = self.week(day).get_json()
        sunday = data["days"][6]
        self.assertEqual((sunday["weekday"], sunday["closed"]), (6, "Closed on Sundays"))
        self.assertFalse([s for s in data["slots"] if s["date"] == sunday["date"]])

        # Christmas from the fixed-date list (tests run with the holiday API "down").
        christmas = today().replace(month=12, day=25)
        if christmas <= today():
            christmas = christmas.replace(year=christmas.year + 1)
        data = self.week(christmas).get_json()
        cell = next(d for d in data["days"] if d["date"] == christmas.isoformat())
        self.assertEqual(cell["holiday"], "Christmas Day")
        self.assertTrue(cell["closed"].startswith("Closed") or cell["closed"].startswith("Booking"))
        self.assertEqual(data["holiday_source"], "fallback")

    def test_holiday_from_the_api_closes_the_day(self):
        day = next_open_day()
        holidays._cache[day.year] = (float("inf"), [{"date": day.isoformat(), "name": "Special Non-working Day"}])
        try:
            self.login_as("tutee")
            data = self.week(day).get_json()
        finally:
            holidays.clear_cache()
        cell = next(d for d in data["days"] if d["date"] == day.isoformat())
        self.assertEqual(cell["closed"], "Closed: Special Non-working Day")
        self.assertFalse([s for s in data["slots"] if s["date"] == day.isoformat()])

    def test_past_days_and_days_past_the_booking_window_are_closed(self):
        self.login_as("tutee")
        last_week = self.week(today() - timedelta(days=7)).get_json()
        self.assertTrue(all(d["closed"] for d in last_week["days"]))
        self.assertEqual(last_week["slots"], [])
        far = self.week(today() + timedelta(days=90)).get_json()
        self.assertEqual(far["slots"], [])

    def test_subject_filter_includes_tutors_of_later_subjects(self):
        self.login_as("tutee")
        day = next_open_day()
        cc101 = self.week(day, subject_id=self.cc101).get_json()
        self.assertEqual(sorted(t["full_name"] for t in cc101["tutors"]), ["Tina Santos", "Tom Lim"])  # Tina via CC103's chain
        cc103 = self.week(day, subject_id=self.cc103).get_json()
        self.assertEqual([t["full_name"] for t in cc103["tutors"]], ["Tina Santos"])
        self.assertEqual(self.names(self.slot(cc103, day, 14 * 60)), ["Tina Santos"])
        nobody = self.week(day, subject_id=self.math).get_json()
        self.assertEqual((nobody["tutors"], nobody["slots"]), ([], []))

    def test_tutor_filter(self):
        self.login_as("tutee")
        day = next_open_day()
        data = self.week(day, tutor_id=self.tutor2).get_json()
        self.assertEqual({t["full_name"] for s in data["slots"] for t in s["tutors"]}, {"Tom Lim"})
        self.assertEqual(len(data["tutors"]), 2)  # the filter's list still offers everyone

    def test_month_view_counts_free_tutors_without_slot_lists(self):
        self.login_as("tutee")
        day = next_open_day()
        start = monday_of(day)
        data = self.client.get("/api/calendar", query_string={"view": "month", "from": start.isoformat(), "to": (start + timedelta(days=41)).isoformat()}).get_json()
        self.assertEqual(len(data["days"]), 42)
        self.assertEqual(data["slots"], [])
        cell = next(d for d in data["days"] if d["date"] == day.isoformat())
        self.assertEqual(cell["free_tutors"], 2)

    def test_sessions_shown_to_each_person(self):
        day = next_open_day()
        mine = self.insert_request("scheduled", day=day, start=9 * 60)
        other = self.insert_request("pending", day=day, start=14 * 60, tutee=self.tutee2, tutor=self.tutor2, subject=self.cc101)
        self.login_as("tutee")
        sessions = self.week(day).get_json()["sessions"]
        self.assertEqual([(s["id"], s["with"]) for s in sessions], [(mine, "with Tina Santos")])
        self.login_as("tutor")
        self.assertEqual([s["with"] for s in self.week(day).get_json()["sessions"]], ["tutoring Ana Reyes"])
        self.login_as("coordinator")
        self.assertEqual({s["id"] for s in self.week(day).get_json()["sessions"]}, {mine, other})

    def test_bad_ranges(self):
        self.login_as("tutee")
        start = monday_of(next_open_day())
        body = self.assertError(self.client.get("/api/calendar", query_string={"view": "week", "from": "soon", "to": "2026-02-30"}), 400)
        self.assertEqual(set(body["fields"]), {"from", "to"})
        body = self.assertError(self.client.get("/api/calendar", query_string={"view": "week", "from": start.isoformat(), "to": (start + timedelta(days=7)).isoformat()}), 400)
        self.assertIn("at most 7 days", body["fields"]["to"])
        body = self.assertError(self.client.get("/api/calendar", query_string={"view": "week", "from": start.isoformat(), "to": (start - timedelta(days=1)).isoformat()}), 400)
        self.assertIn("before", body["fields"]["to"])
        self.assertError(self.client.get("/api/calendar", query_string={"view": "year", "from": start.isoformat(), "to": start.isoformat()}), 400)
        self.assertError(self.week(subject_id="abc"), 400)

    def test_log_in_needed(self):
        self.assertError(self.week(), 401)
        self.assertEqual(self.client.get("/calendar").status_code, 302)
        self.login_as("tutor")
        page = self.client.get("/calendar")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Tutoring calendar", page.data)
