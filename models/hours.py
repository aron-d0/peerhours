"""Service hours and certificate tiers.

Student services gives tutors a certificate at 20, 40 and 80 confirmed
hours. Minutes are stored (never fractions of hours), so totals are exact.
"""

# (tier name, hours needed), highest first. A tuple: the tiers never change at run time.
CERTIFICATE_TIERS = (("Gold", 80), ("Silver", 40), ("Bronze", 20))


def tier_for(minutes):
    """Highest tier reached for a number of confirmed minutes, or None."""
    for name, hours_needed in CERTIFICATE_TIERS:
        if minutes >= hours_needed * 60:
            return name
    return None


def next_tier(minutes):
    """(tier name, minutes still needed) for the next tier, or None at Gold."""
    for name, hours_needed in reversed(CERTIFICATE_TIERS):
        if minutes < hours_needed * 60:
            return name, hours_needed * 60 - minutes
    return None


class HoursSummary:
    def __init__(self, tutor_id, full_name, minutes, sessions, pending_minutes=0):
        self.tutor_id = tutor_id
        self.full_name = full_name
        self.minutes = minutes
        self.sessions = sessions
        self.pending_minutes = pending_minutes  # logged but not yet confirmed

    @property
    def hours(self):
        return self.minutes // 60

    @property
    def leftover_minutes(self):
        return self.minutes % 60

    @property
    def tier(self):
        return tier_for(self.minutes)

    def progress_percent(self):
        """How far toward the next tier, 0–100 (100 at Gold)."""
        upcoming = next_tier(self.minutes)
        if upcoming is None:
            return 100
        name, _needed = upcoming
        target = dict(CERTIFICATE_TIERS)[name] * 60
        return min(100, self.minutes * 100 // target)

    def to_dict(self):
        upcoming = next_tier(self.minutes)
        return {
            "tutor_id": self.tutor_id,
            "full_name": self.full_name,
            "minutes": self.minutes,
            "hours": self.hours,
            "leftover_minutes": self.leftover_minutes,
            "display": f"{self.hours} h {self.leftover_minutes:02d} min",
            "sessions": self.sessions,
            "pending_minutes": self.pending_minutes,
            "tier": self.tier,
            "next_tier": upcoming[0] if upcoming else None,
            "minutes_to_next_tier": upcoming[1] if upcoming else 0,
            "progress_percent": self.progress_percent(),
        }
