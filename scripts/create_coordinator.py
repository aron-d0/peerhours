"""Create a coordinator account from the terminal:  python -m scripts.create_coordinator

Coordinators can't sign themselves up on the website (anyone could then
approve hours), so the first one for a new office is made here by someone
with access to the server.
"""

import getpass
import sys

from config import Config
from db import connect, init_schema, query_one, transaction
from errors import ValidationError
from models.user import User
from services.validation import Form

MAX_TRIES = 3


def ask(prompt, check):
    """Keep asking until check() accepts the answer, at most MAX_TRIES times."""
    tries = 0
    while True:
        tries += 1
        answer = input(prompt).strip()
        try:
            return check(answer)
        except ValidationError as error:
            message = next(iter(error.fields.values()), error.message)
            print(f"  {message}")
            if tries >= MAX_TRIES:
                raise SystemExit("Too many tries; nothing was saved.") from None
            continue


def _check(field, value, method_name, *args):
    form = Form({field: value})
    result = getattr(form, method_name)(field, *args)
    form.check()
    return result


def main():
    conn = connect(Config.DATABASE_PATH)
    init_schema(conn)
    print("New coordinator account")
    name = ask("Full name: ", lambda v: _check("full_name", v, "name", "Full name"))
    email = ask("E-mail: ", lambda v: _check("email", v, "email"))
    if query_one(conn, "SELECT 1 FROM users WHERE email = ?", (email,)):
        print("That e-mail already has an account.")
        return 1
    office = input("Office (e.g. College of Computing): ").strip() or "Student Services Office"

    while True:
        password = getpass.getpass("Password (8+ characters, hidden): ")
        if len(password) < 8:
            print("  Too short.")
            continue
        if getpass.getpass("Type it again: ") != password:
            print("  They don't match.")
            continue
        break

    with transaction(conn):
        conn.execute(
            "INSERT INTO users (role, full_name, email, password_hash, program) VALUES ('coordinator', ?, ?, ?, ?)",
            (name, email, User.hash_password(password), office),
        )
    print(f"Created {name} <{email}>. They can log in now.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
