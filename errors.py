"""PeerHours' own exceptions.

They form one family tree, so code can catch exactly what it expects:

    PeerHoursError
    ├── ApiError                  (anything that becomes an HTTP error reply)
    │   ├── ValidationError       400  the input itself is wrong
    │   ├── AuthenticationError   401  not logged in / wrong password
    │   ├── PermissionDenied      403  logged in, but not allowed
    │   ├── NotFound              404
    │   ├── ConflictError         409  valid input that clashes with saved data
    │   │   └── TransitionError   409  a status change the workflow forbids
    │   └── RateLimited           429
    ├── HolidayServiceError       the Nager.Date API failed (never shown raw)
    └── PipelineError             a whole pipeline run cannot continue
        └── RowRejected           one CSV row is bad; the run goes on without it

app.py turns every ApiError into the same JSON shape: {"error": "..."}.
"""


class PeerHoursError(Exception):
    """Base class for every error this project raises on purpose."""


class ApiError(PeerHoursError):
    status = 500

    def __init__(self, message, fields=None):
        super().__init__(message)
        self.message = message
        self.fields = fields or {}  # per-field messages for forms: {"email": "..."}

    def to_dict(self):
        body = {"error": self.message}
        if self.fields:
            body["fields"] = self.fields
        return body


class ValidationError(ApiError):
    status = 400


class AuthenticationError(ApiError):
    status = 401


class PermissionDenied(ApiError):
    status = 403


class NotFound(ApiError):
    status = 404


class ConflictError(ApiError):
    status = 409


class TransitionError(ConflictError):
    """Raised when a request is moved to a status its current one can't reach."""

    def __init__(self, current, wanted):
        super().__init__(f"A {current.replace('_', ' ')} request can't be changed to {wanted.replace('_', ' ')}.")
        self.current = current
        self.wanted = wanted


class RateLimited(ApiError):
    status = 429


class HolidayServiceError(PeerHoursError):
    """The holiday API timed out, was unreachable, or answered with an error."""


class PipelineError(PeerHoursError):
    """Stops a pipeline run (for example: the CSV file is missing)."""


class RowRejected(PipelineError):
    """One input row failed a check. Carries the reason shown in the run log."""

    def __init__(self, row_number, reason):
        super().__init__(f"Row {row_number}: {reason}")
        self.row_number = row_number
        self.reason = reason
