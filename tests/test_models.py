"""Classes: inheritance, overridden and inherited methods, the workflow table, recursion."""

import unittest
from datetime import date

from tests.helpers import FAST_HASH, PASSWORD  # noqa: F401  (sets up the test environment)

from errors import PermissionDenied, TransitionError
from models.hours import HoursSummary
from models.matching import (
    DEFAULT_RULES,
    Candidate,
    Matcher,
    MatchQuery,
    MatchRule,
    ScheduleRule,
    SubjectRule,
)
from models.request import (
    FINAL_STATUSES,
    ROLE_TRANSITIONS,
    STATUS_TRANSITIONS,
    allowed_actions,
    assert_transition,
    can_transition,
)
from models.subjects import covered_subjects, prerequisite_chain, would_create_cycle
from models.user import Coordinator, Tutee, Tutor, User


def row(role, **extra):
    base = {"id": 1, "role": role, "full_name": "Ana Reyes", "email": "ana@x.test", "password_hash": FAST_HASH,
            "program": "BSIT", "year_level": 2, "bio": "", "is_active": 1}
    base.update(extra)
    return base


class UserClassTests(unittest.TestCase):
    def test_from_row_builds_the_right_child_class(self):
        self.assertIsInstance(User.from_row(row("tutee")), Tutee)
        self.assertIsInstance(User.from_row(row("tutor")), Tutor)
        self.assertIsInstance(User.from_row(row("coordinator")), Coordinator)

    def test_unknown_role_falls_back_to_the_parent_class(self):
        user = User.from_row(row("visitor"))
        self.assertIs(type(user), User)
        self.assertEqual(user.home_path(), "/")

    def test_home_path_is_overridden_per_role(self):
        homes = {cls.role: cls(1, "A B", "a@x.test", FAST_HASH).home_path() for cls in (Tutee, Tutor, Coordinator)}
        self.assertEqual(homes, {"tutee": "/tutee", "tutor": "/tutor", "coordinator": "/coordinator"})

    def test_describe_is_overridden(self):
        self.assertIn("tutee (BSIT, year 2)", User.from_row(row("tutee")).describe())
        self.assertIn("peer tutor", User.from_row(row("tutor")).describe())
        self.assertIn("coordinator", User.from_row(row("coordinator")).describe())

    def test_check_password_is_inherited_by_every_role(self):
        for role in ("tutee", "tutor", "coordinator"):
            user = User.from_row(row(role))
            self.assertNotIn("check_password", type(user).__dict__)  # not redefined in the child
            self.assertTrue(user.check_password(PASSWORD))
            self.assertFalse(user.check_password("wrong-password"))

    def test_password_hash_is_private_and_never_serialized(self):
        user = User.from_row(row("tutee"))
        with self.assertRaises(AttributeError):
            _ = user.__password_hash  # noqa: SLF001 - name mangling makes this fail outside the class
        self.assertEqual(user._User__password_hash, FAST_HASH)  # the mangled name Python actually uses
        self.assertNotIn("password_hash", user.to_dict())
        self.assertNotIn(FAST_HASH, str(user.to_dict()))

    def test_protected_first_name(self):
        self.assertEqual(User.from_row(row("tutee"))._first_name, "Ana")

    def test_permissions_differ_by_role(self):
        tutee, coordinator = User.from_row(row("tutee")), User.from_row(row("coordinator"))
        self.assertTrue(tutee.can("request.create"))
        self.assertFalse(tutee.can("pipeline.run"))
        self.assertTrue(coordinator.can("pipeline.run"))

    def test_hash_password_salts_each_hash(self):
        self.assertNotEqual(User.hash_password("same-password"), User.hash_password("same-password"))


class WorkflowTests(unittest.TestCase):
    def test_final_statuses_have_no_way_out(self):
        self.assertEqual(FINAL_STATUSES, {"confirmed", "declined", "cancelled", "no_show", "voided"})
        for status in FINAL_STATUSES:
            self.assertEqual(STATUS_TRANSITIONS[status], ())

    def test_can_transition(self):
        self.assertTrue(can_transition("pending", "scheduled"))
        self.assertFalse(can_transition("pending", "confirmed"))  # skipping steps
        self.assertFalse(can_transition("confirmed", "voided"))  # leaving a final status
        self.assertFalse(can_transition("made-up", "pending"))

    def test_assert_transition_raises_transition_error_for_impossible_changes(self):
        with self.assertRaises(TransitionError) as caught:
            assert_transition("cancelled", "scheduled", "tutor")
        self.assertEqual((caught.exception.current, caught.exception.wanted), ("cancelled", "scheduled"))

    def test_assert_transition_raises_permission_denied_for_the_wrong_role(self):
        with self.assertRaises(PermissionDenied):
            assert_transition("pending", "scheduled", "tutee")  # only the tutor accepts
        with self.assertRaises(PermissionDenied):
            assert_transition("logged", "confirmed", "tutor")  # tutors can't confirm their own hours

    def test_every_role_transition_is_also_a_workflow_transition(self):
        for role, pairs in ROLE_TRANSITIONS.items():
            for current, wanted in pairs:
                self.assertTrue(can_transition(current, wanted), (role, current, wanted))

    def test_allowed_actions(self):
        self.assertEqual(allowed_actions("pending", "tutor"), ["scheduled", "declined"])
        self.assertEqual(allowed_actions("logged", "tutee"), ["confirmed", "disputed"])
        self.assertEqual(allowed_actions("confirmed", "coordinator"), [])


def candidate(depth=0, windows=((480, 1020),), busy=()):
    return Candidate({"id": 1, "full_name": "Tina"}, depth, windows, busy)


QUERY = MatchQuery(subject_id=3, day=date(2026, 12, 14), start=9 * 60, duration=60)


class MatchRuleTests(unittest.TestCase):
    def test_base_rule_must_be_overridden(self):
        with self.assertRaises(NotImplementedError):
            MatchRule().score(candidate(), QUERY)

    def test_describe_is_inherited_unchanged(self):
        for rule in (SubjectRule(), ScheduleRule()):
            self.assertNotIn("describe", type(rule).__dict__)
            self.assertIn(f"up to {rule.max_points} points", rule.describe())

    def test_subject_rule_scores_by_distance_in_the_prerequisite_chain(self):
        rule = SubjectRule()
        self.assertEqual(rule.score(candidate(depth=0), QUERY).points, 50)
        self.assertEqual(rule.score(candidate(depth=1), QUERY).points, 40)
        self.assertEqual(rule.score(candidate(depth=9), QUERY).points, 10)  # floor
        self.assertIsNone(rule.score(candidate(depth=None), QUERY))

    def test_schedule_rule_needs_a_window_that_covers_the_whole_session(self):
        rule = ScheduleRule()
        self.assertEqual(rule.score(candidate(windows=((540, 600),)), QUERY).points, 50)  # exactly fits: boundary
        self.assertIsNone(rule.score(candidate(windows=((560, 700),)), QUERY))  # starts too late
        self.assertIsNone(rule.score(candidate(windows=()), QUERY))

    def test_schedule_rule_refuses_overlaps_but_allows_back_to_back(self):
        rule = ScheduleRule()
        self.assertIsNone(rule.score(candidate(busy=((570, 630),)), QUERY))
        self.assertIsNotNone(rule.score(candidate(busy=((480, 540),)), QUERY))  # ends at 9:00 when we start
        self.assertIsNotNone(rule.score(candidate(busy=((600, 660),)), QUERY))  # starts at 10:00 when we end

    def test_matching_is_by_subject_and_schedule_only(self):
        self.assertEqual([type(rule) for rule in DEFAULT_RULES], [SubjectRule, ScheduleRule])

    def test_matcher_ranks_best_first_and_drops_ruled_out_tutors(self):
        a = Candidate({"id": 1, "full_name": "Prereq Pia"}, 1, ((480, 1020),), ())
        b = Candidate({"id": 2, "full_name": "Direct Dan"}, 0, ((480, 1020),), ())
        c = Candidate({"id": 3, "full_name": "Wrong Subject"}, None, ((480, 1020),), ())
        ranked = Matcher().rank([a, b, c], QUERY)
        self.assertEqual([m["tutor"]["full_name"] for m in ranked], ["Direct Dan", "Prereq Pia"])
        self.assertEqual(ranked[0]["score"], 100)
        self.assertEqual(ranked[0]["max_score"], 100)
        self.assertEqual(len(ranked[0]["breakdown"]), 2)

    def test_matcher_breaks_ties_by_name(self):
        x = Candidate({"id": 1, "full_name": "Zed"}, 0, ((480, 1020),), ())
        y = Candidate({"id": 2, "full_name": "Amy"}, 0, ((480, 1020),), ())
        self.assertEqual([m["tutor"]["full_name"] for m in Matcher().rank([x, y], QUERY)], ["Amy", "Zed"])

    def test_matcher_accepts_a_custom_rule_list(self):
        self.assertEqual(Matcher([SubjectRule()]).max_total, 50)


class PrerequisiteRecursionTests(unittest.TestCase):
    CHAIN = {4: 3, 3: 2, 2: 1, 1: None, 9: None}

    def test_chain_nearest_first(self):
        self.assertEqual(prerequisite_chain(4, self.CHAIN), [3, 2, 1])

    def test_base_case_no_prerequisite(self):
        self.assertEqual(prerequisite_chain(1, self.CHAIN), [])
        self.assertEqual(prerequisite_chain(42, self.CHAIN), [])  # unknown subject

    def test_base_case_cycle_stops(self):
        looped = {1: 2, 2: 3, 3: 1}
        self.assertEqual(sorted(prerequisite_chain(1, looped)), [2, 3])

    def test_covered_subjects_keeps_the_shortest_distance(self):
        self.assertEqual(covered_subjects({4}, self.CHAIN), {4: 0, 3: 1, 2: 2, 1: 3})
        self.assertEqual(covered_subjects({4, 2}, self.CHAIN), {4: 0, 2: 0, 3: 1, 1: 1})

    def test_would_create_cycle(self):
        self.assertTrue(would_create_cycle(1, 4, self.CHAIN))  # 4 already needs 1
        self.assertTrue(would_create_cycle(3, 3, self.CHAIN))
        self.assertFalse(would_create_cycle(9, 4, self.CHAIN))
        self.assertFalse(would_create_cycle(4, None, self.CHAIN))


class HoursTests(unittest.TestCase):
    def test_any_confirmed_minutes_earn_a_certificate(self):
        self.assertFalse(HoursSummary(1, "T", 0, 0, pending_minutes=90).has_certificate)  # only waiting hours
        self.assertTrue(HoursSummary(1, "T", 1, 1).has_certificate)  # boundary: one confirmed minute

    def test_summary_splits_minutes_with_floor_division_and_modulo(self):
        summary = HoursSummary(1, "Tina", 125, 2)
        self.assertEqual((summary.hours, summary.leftover_minutes), (2, 5))
        self.assertEqual(summary.to_dict()["display"], "2 h 05 min")

    def test_summary_has_no_ranking_levels(self):
        self.assertNotIn("tier", HoursSummary(1, "T", 125, 2).to_dict())


if __name__ == "__main__":
    unittest.main()
