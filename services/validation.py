"""Input validation for every POST and PUT body.

A Form collects one message per field instead of stopping at the first
problem, so a form can highlight everything wrong in one go. form.check()
then raises a single ValidationError (HTTP 400) carrying all of them.
"""

import re

from errors import ValidationError
from services.timeutil import parse_date, parse_time

# Deliberately simple: something@something.something, no spaces. Stricter
# patterns reject real addresses; the only true test of an address is
# sending to it.
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
NAME_PATTERN = re.compile(r"^[A-Za-zÀ-ÖØ-öø-ÿÑñ][A-Za-zÀ-ÖØ-öø-ÿÑñ .'\-]*$")

PASSWORD_MIN = 8
PASSWORD_MAX = 128  # hashing a megabyte "password" would be a cheap way to tie up the server


class Form:
    def __init__(self, data):
        if not isinstance(data, dict):
            raise ValidationError("Send the details as a JSON object.")
        self.data = data
        self.errors = {}

    def error(self, field, message):
        # Keep the first message per field: it is usually the most basic one.
        self.errors.setdefault(field, message)

    def _raw(self, field):
        value = self.data.get(field)
        return value.strip() if isinstance(value, str) else value

    def text(self, field, label, *, min_len=1, max_len=200, required=True):
        value = self._raw(field)
        if value in (None, ""):
            if required:
                self.error(field, f"{label} is required.")
            return "" if not required else None
        if not isinstance(value, str):
            self.error(field, f"{label} must be text.")
            return None
        if len(value) < min_len:
            self.error(field, f"{label} must be at least {min_len} characters.")
        elif len(value) > max_len:
            self.error(field, f"{label} must be at most {max_len} characters.")
        return value

    def name(self, field, label):
        value = self.text(field, label, min_len=2, max_len=80)
        if value and not NAME_PATTERN.match(value):
            self.error(field, f"{label} can only use letters, spaces, apostrophes, periods and hyphens.")
        return value

    def email(self, field="email"):
        value = self.text(field, "E-mail", max_len=120)
        if value and not EMAIL_PATTERN.match(value):
            self.error(field, "Enter an e-mail address like name@example.com.")
        return value.lower() if value else value

    def password(self, field="password"):
        value = self.data.get(field)
        if not isinstance(value, str) or value == "":
            self.error(field, "Password is required.")
            return None
        if len(value) < PASSWORD_MIN:
            self.error(field, f"Password must be at least {PASSWORD_MIN} characters.")
        elif len(value) > PASSWORD_MAX:
            self.error(field, f"Password must be at most {PASSWORD_MAX} characters.")
        return value

    def integer(self, field, label, *, minimum, maximum, step=None, required=True):
        value = self.data.get(field)
        if value in (None, ""):
            if required:
                self.error(field, f"{label} is required.")
            return None
        # bool is a subclass of int in Python, so True would otherwise pass as 1.
        if isinstance(value, bool):
            self.error(field, f"{label} must be a whole number.")
            return None
        try:
            number = int(value)
        except (TypeError, ValueError):
            self.error(field, f"{label} must be a whole number.")
            return None
        if isinstance(value, float) and value != number:
            self.error(field, f"{label} must be a whole number.")
            return None
        if not minimum <= number <= maximum:
            self.error(field, f"{label} must be between {minimum} and {maximum}.")
        elif step and number % step:
            self.error(field, f"{label} must be in steps of {step}.")
        return number

    def date(self, field, label):
        value = self._raw(field)
        if not value:
            self.error(field, f"{label} is required.")
            return None
        parsed = parse_date(value)
        if parsed is None:
            self.error(field, f"{label} must be a real date (YYYY-MM-DD).")
        return parsed

    def time(self, field, label):
        value = self._raw(field)
        if not value:
            self.error(field, f"{label} is required.")
            return None
        minutes = parse_time(value)
        if minutes is None:
            self.error(field, f"{label} must be a time like 13:30.")
        return minutes

    def choice(self, field, label, options):
        value = self._raw(field)
        if value not in options:
            self.error(field, f"{label} must be one of: {', '.join(options)}.")
            return None
        return value

    def id_list(self, field, label, *, max_items=20):
        value = self.data.get(field)
        if not isinstance(value, list):
            self.error(field, f"{label} must be a list.")
            return []
        if len(value) > max_items:
            self.error(field, f"Choose at most {max_items} {label.lower()}.")
            return []
        ids = []
        for item in value:
            if isinstance(item, bool) or not isinstance(item, int) or item < 1:
                self.error(field, f"{label} must be a list of IDs.")
                return []
            ids.append(item)
        return sorted(set(ids))  # a set drops repeats: [3, 3, 1] -> [1, 3]

    def check(self, message="Please fix the highlighted fields."):
        if self.errors:
            raise ValidationError(message, self.errors)
