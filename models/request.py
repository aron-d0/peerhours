"""The tutoring request workflow, written down as data.

Every status change in the system goes through can_transition(), so this
table IS the workflow:

    pending ──► scheduled ──► logged ──► confirmed
       │            │            │
       ├► declined  ├► cancelled └► disputed ──► confirmed
       └► cancelled └► no_show              └──► voided

- pending:   a tutee asked a chosen tutor; the slot is held.
- scheduled: the tutor accepted. The session will happen.
- logged:    the tutor recorded how long it actually took.
- confirmed: the tutee agreed, so the minutes count as service hours.
- disputed:  the tutee disagreed; a coordinator decides.
- declined, cancelled, no_show, voided: final. Nothing leaves them.

Hours only count after a second person agrees (tutee or coordinator).
That is the point of the system: paper logs could be filled in by the
tutor alone.
"""

from errors import PermissionDenied, TransitionError

STATUS_TRANSITIONS = {
    "pending": ("scheduled", "declined", "cancelled"),
    "scheduled": ("logged", "cancelled", "no_show"),
    "logged": ("confirmed", "disputed"),
    "disputed": ("confirmed", "voided"),
    "confirmed": (),
    "declined": (),
    "cancelled": (),
    "no_show": (),
    "voided": (),
}

STATUSES = tuple(STATUS_TRANSITIONS)
FINAL_STATUSES = frozenset(status for status, nexts in STATUS_TRANSITIONS.items() if not nexts)

# A pending or scheduled request holds the tutor's (and tutee's) time slot.
SLOT_HOLDING_STATUSES = ("pending", "scheduled")

# Who may make each change. Anything missing here is refused even if the
# workflow allows it: e.g. a tutee can't accept a request for the tutor.
ROLE_TRANSITIONS = {
    "tutee": {("pending", "cancelled"), ("scheduled", "cancelled"), ("logged", "confirmed"), ("logged", "disputed")},
    "tutor": {("pending", "scheduled"), ("pending", "declined"), ("scheduled", "cancelled"), ("scheduled", "no_show"), ("scheduled", "logged")},
    "coordinator": {("disputed", "confirmed"), ("disputed", "voided"), ("pending", "cancelled"), ("scheduled", "cancelled")},
}

STATUS_LABELS = {
    "pending": "Waiting for tutor",
    "scheduled": "Scheduled",
    "logged": "Hours logged, waiting for tutee",
    "confirmed": "Confirmed",
    "disputed": "Disputed, coordinator reviewing",
    "declined": "Declined",
    "cancelled": "Cancelled",
    "no_show": "Tutee didn't show",
    "voided": "Voided by coordinator",
}

# Session length limits, in minutes. Quarter-hour steps match how paper
# logs were filled in, and 3 hours is the longest a room is booked.
DURATION_MIN, DURATION_MAX, DURATION_STEP = 30, 180, 15
# How far ahead a session can be booked: the current term only.
BOOK_AHEAD_DAYS = 60
# Logged minutes may run over the plan a little, never wildly.
LOG_MIN, LOG_MAX_OVER_PLAN = 15, 60
# Sessions run during campus hours.
CAMPUS_OPEN, CAMPUS_CLOSE = 7 * 60, 19 * 60


def can_transition(current, wanted):
    return wanted in STATUS_TRANSITIONS.get(current, ())


def assert_transition(current, wanted, role):
    """Raise unless `role` may move a request from `current` to `wanted`."""
    if not can_transition(current, wanted):
        raise TransitionError(current, wanted)
    if (current, wanted) not in ROLE_TRANSITIONS.get(role, set()):
        raise PermissionDenied(f"A {role} can't mark a {current} request as {wanted.replace('_', ' ')}.")


def allowed_actions(current, role):
    """The statuses this role could move the request to next (for buttons)."""
    return [wanted for wanted in STATUS_TRANSITIONS.get(current, ()) if (current, wanted) in ROLE_TRANSITIONS.get(role, set())]
