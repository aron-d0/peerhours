"""Clean free text before it is validated or saved."""

import re
import unicodedata

# Control bytes (except tab and newline), zero-width characters and the
# bidi override marks. They render as nothing but can hide or reorder
# text, e.g. a name that displays as "Ana" but sorts and searches as
# something else. They arrive mostly by pasting from old documents.
_INVISIBLE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f​-‏‪-‮⁦-⁩﻿]")
_SPACES = re.compile(r"[ \t]+")

# Passwords are compared exactly as typed, so they are never "cleaned".
SKIP_FIELDS = frozenset({"password", "password_confirm", "current_password", "new_password"})


def clean_text(value):
    """Normalise one string: NFC form, no invisible characters, single spaces, trimmed."""
    if not isinstance(value, str):
        return value
    value = unicodedata.normalize("NFC", value)
    value = _INVISIBLE.sub("", value)
    lines = [_SPACES.sub(" ", line).strip() for line in value.replace("\r\n", "\n").split("\n")]
    return "\n".join(lines).strip()


def clean_payload(data):
    """Clean every string in a JSON body, including inside lists and nested objects."""
    if isinstance(data, dict):
        return {key: (value if key in SKIP_FIELDS else clean_payload(value)) for key, value in data.items()}
    if isinstance(data, list):
        return [clean_payload(item) for item in data]
    return clean_text(data)
