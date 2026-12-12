"""Service hours for the tutors' summary and certificate list.

Minutes are stored (never fractions of hours), so totals are exact. A tutor
appears on the certificate list once they have confirmed service hours; the
certificate states exactly how many.
"""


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
    def has_certificate(self):
        """Any confirmed service earns a certificate that states the hours."""
        return self.minutes > 0

    def to_dict(self):
        return {
            "tutor_id": self.tutor_id,
            "full_name": self.full_name,
            "minutes": self.minutes,
            "hours": self.hours,
            "leftover_minutes": self.leftover_minutes,
            "display": f"{self.hours} h {self.leftover_minutes:02d} min",
            "sessions": self.sessions,
            "pending_minutes": self.pending_minutes,
        }
