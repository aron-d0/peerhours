"""Accounts: sign-up, log-in and the coordinator's user list."""

import time
from collections import deque

from db import query_all, query_one, transaction
from errors import AuthenticationError, ConflictError, NotFound, RateLimited, ValidationError
from models.user import SELF_SIGNUP_ROLES, User
from services import audit
from services.validation import Form

ROLES = ("tutee", "tutor", "coordinator")

# Log-in throttle: at most 8 failed tries per e-mail per 10 minutes. Keyed
# by e-mail, not IP address, because a whole computer lab shares one
# address: an IP limit would lock out a class because of one typo-prone student.
MAX_FAILED_LOGINS = 8
FAILED_LOGIN_WINDOW = 10 * 60
_failed_logins = {}  # email -> deque of failure times


def reset_login_throttle():
    _failed_logins.clear()


def _too_many_failures(email):
    attempts = _failed_logins.get(email)
    if not attempts:
        return False
    cutoff = time.monotonic() - FAILED_LOGIN_WINDOW
    while attempts and attempts[0] < cutoff:
        attempts.popleft()
    return len(attempts) >= MAX_FAILED_LOGINS


def get_user(conn, user_id):
    row = query_one(conn, "SELECT * FROM users WHERE id = ?", (user_id,))
    if row is None:
        raise NotFound("That user doesn't exist.")
    return User.from_row(row)


def register(conn, data):
    form = Form(data)
    full_name = form.name("full_name", "Full name")
    email = form.email()
    password = form.password()
    role = form.choice("role", "Role", SELF_SIGNUP_ROLES)
    program = form.text("program", "Program", min_len=2, max_len=60)
    year_level = form.integer("year_level", "Year level", minimum=1, maximum=5)
    form.check()

    if query_one(conn, "SELECT 1 FROM users WHERE email = ?", (email,)):
        raise ConflictError("An account with that e-mail already exists. Try logging in.", {"email": "Already registered."})

    with transaction(conn):
        cursor = conn.execute(
            "INSERT INTO users (role, full_name, email, password_hash, program, year_level) VALUES (?, ?, ?, ?, ?, ?)",
            (role, full_name, email, User.hash_password(password), program, year_level),
        )
        audit.record(conn, cursor.lastrowid, "user.register", f"user:{cursor.lastrowid}", {"role": role})
    return get_user(conn, cursor.lastrowid)


def login(conn, data):
    form = Form(data)
    email = form.email()
    password = form.data.get("password")
    if not isinstance(password, str) or not password:
        form.error("password", "Password is required.")
    form.check("Enter your e-mail and password.")

    if _too_many_failures(email):
        raise RateLimited("Too many failed log-ins for this account. Wait 10 minutes and try again.")

    row = query_one(conn, "SELECT * FROM users WHERE email = ?", (email,))
    user = User.from_row(row) if row else None
    # One message for "no such account" and "wrong password": telling them
    # apart would let anyone check which students have accounts.
    if user is None or not user.check_password(password):
        _failed_logins.setdefault(email, deque()).append(time.monotonic())
        raise AuthenticationError("That e-mail and password don't match an account.")
    if not user.is_active:
        raise AuthenticationError("This account has been deactivated. Please see the student services office.")
    _failed_logins.pop(email, None)
    return user


def list_users(conn, role=None, search=""):
    sql = "SELECT * FROM users"
    clauses, params = [], []
    if role:
        if role not in ROLES:
            raise ValidationError(f"Role must be one of: {', '.join(ROLES)}.")
        clauses.append("role = ?")
        params.append(role)
    if search:
        clauses.append("(full_name LIKE ? OR email LIKE ?)")
        like = f"%{search}%"
        params += [like, like]
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY role, full_name"
    return [User.from_row(row) for row in query_all(conn, sql, params)]


def role_counts(conn):
    return {row["role"]: row["n"] for row in query_all(conn, "SELECT role, COUNT(*) AS n FROM users GROUP BY role")}


def update_user(conn, actor, user_id, data):
    """Coordinator edit: name, program, year level, active/inactive."""
    user = get_user(conn, user_id)
    form = Form(data)
    full_name = form.name("full_name", "Full name")
    program = form.text("program", "Program", min_len=0, max_len=60, required=False)
    year_level = form.integer("year_level", "Year level", minimum=1, maximum=5, required=False)
    is_active = data.get("is_active", user.is_active)
    if not isinstance(is_active, bool):
        form.error("is_active", "Active must be true or false.")
    form.check()
    if user.id == actor.id and not is_active:
        raise ConflictError("You can't deactivate your own account.")

    with transaction(conn):
        conn.execute(
            "UPDATE users SET full_name = ?, program = ?, year_level = ?, is_active = ? WHERE id = ?",
            (full_name, program or "", year_level, int(is_active), user_id),
        )
        audit.record(conn, actor.id, "user.update", f"user:{user_id}", {"is_active": is_active})
    return get_user(conn, user_id)
