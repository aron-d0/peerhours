"""Ranking tutors for a tutee's request.

Each rule is a class with one job, and all of them share the MatchRule
parent. The Matcher just asks every rule for a score() and adds them up;
it never needs to know which rule is which (polymorphism). Adding a rule
later (say, "same program") is one new class, no change to the Matcher.

A rule returns a Score, or None to rule the tutor out completely.
"""

from typing import NamedTuple

from services.timeutil import format_time, overlaps

# A tutor with this many sessions in the same week is not offered more.
# Peer tutors are students too; the coordinator set this limit.
MAX_SESSIONS_PER_WEEK = 6


class Score(NamedTuple):
    points: int
    note: str


class MatchQuery(NamedTuple):
    subject_id: int
    day: object  # datetime.date
    start: int  # minutes after midnight
    duration: int  # minutes

    @property
    def end(self):
        return self.start + self.duration


class Candidate(NamedTuple):
    tutor: dict
    subject_depth: object  # 0 = qualified directly, 1+ = via prerequisite chain, None = not qualified
    windows: tuple  # free-time ranges on that weekday: ((start, end), ...)
    busy: tuple  # sessions already held that day: ((start, end), ...)
    weekly_load: int  # pending + scheduled sessions that week


class MatchRule:
    name = "rule"
    max_points = 0

    def score(self, candidate, query):
        """Child classes must override this."""
        raise NotImplementedError(f"{type(self).__name__} must define score()")

    def describe(self):
        # Inherited unchanged by every rule.
        return f"{self.name}: up to {self.max_points} points"


class SubjectRule(MatchRule):
    name = "Subject"
    max_points = 50
    PER_STEP_PENALTY = 10

    def score(self, candidate, query):
        depth = candidate.subject_depth
        if depth is None:
            return None
        if depth == 0:
            return Score(self.max_points, "Tutors this subject")
        # Someone who tutors a later course has passed this one, but a
        # tutor of the subject itself is still the better match.
        points = max(self.max_points - self.PER_STEP_PENALTY * depth, 10)
        return Score(points, f"Tutors a course {depth} step{'s' if depth > 1 else ''} after this one")


class ScheduleRule(MatchRule):
    name = "Schedule"
    max_points = 30

    def score(self, candidate, query):
        for busy_start, busy_end in candidate.busy:
            if overlaps(query.start, query.end, busy_start, busy_end):
                return None  # already booked then: never offer a double booking
        for window_start, window_end in candidate.windows:
            if window_start <= query.start and query.end <= window_end:
                return Score(self.max_points, f"Free {format_time(window_start)}–{format_time(window_end)}")
        return None


class LoadRule(MatchRule):
    name = "Workload"
    max_points = 20

    def score(self, candidate, query):
        load = candidate.weekly_load
        if load >= MAX_SESSIONS_PER_WEEK:
            return None
        # Halve the points for every session already that week (20, 10, 5, ...),
        # so requests spread across tutors instead of piling on the first one.
        points = round(self.max_points * 0.5**load)
        note = "No other sessions this week" if load == 0 else f"{load} other session{'s' if load > 1 else ''} this week"
        return Score(points, note)


DEFAULT_RULES = (SubjectRule(), ScheduleRule(), LoadRule())


class Matcher:
    def __init__(self, rules=DEFAULT_RULES):
        self._rules = tuple(rules)

    @property
    def max_total(self):
        return sum(rule.max_points for rule in self._rules)

    def evaluate(self, candidate, query):
        """One tutor's result, or None if any rule rules them out."""
        breakdown = []
        for rule in self._rules:
            result = rule.score(candidate, query)
            if result is None:
                return None
            breakdown.append({"rule": rule.name, "points": result.points, "max": rule.max_points, "note": result.note})
        return {
            "tutor": candidate.tutor,
            "score": sum(item["points"] for item in breakdown),
            "max_score": self.max_total,
            "breakdown": breakdown,
        }

    def rank(self, candidates, query):
        matches = [match for match in (self.evaluate(c, query) for c in candidates) if match is not None]
        # Best score first; ties broken by name so the order is stable.
        matches.sort(key=lambda match: (-match["score"], match["tutor"]["full_name"]))
        return matches
