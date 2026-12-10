"""Accounts: sign-up, log-in and the coordinator's user list."""

import time
from collections import deque

from db import query_all, query_one, transaction
from errors import AuthenticationError, ConflictError, NotFound, PermissionDenied, RateLimited, ValidationError
from models.user import SELF_SIGNUP_ROLES, User
from services import audit
from services.timeutil import stamp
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


def roles_of(conn, user_id):
    """Every role the account holds, in a fixed order (tutee, tutor, coordinator)."""
    held = {row["role"] for row in query_all(conn, "SELECT role FROM user_roles WHERE user_id = ?", (user_id,))}
    return tuple(role for role in ROLES if role in held)


def load_user(conn, row, acting_as=None):
    """The user object for a users row, acting as `acting_as` if they hold it.

    Otherwise it falls back to their default role (users.role), then to any
    role they hold, so a stale session can never act in a role they lost.
    """
    roles = roles_of(conn, row["id"]) or (row["role"],)
    for choice in (acting_as, row["role"]):
        if choice in roles:
            return User.from_row(row, acting_as=choice, roles=roles)
    return User.from_row(row, acting_as=roles[0], roles=roles)


def get_user(conn, user_id, acting_as=None):
    row = query_one(conn, "SELECT * FROM users WHERE id = ?", (user_id,))
    if row is None:
        raise NotFound("That user doesn't exist.")
    return load_user(conn, row, acting_as)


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
        # One person, one account: a tutee who wants to tutor adds the role after logging in.
        raise ConflictError(
            "An account with that e-mail already exists. Log in, then use “Also tutor” or “Also get help” on your dashboard to add the other role.",
            {"email": "Already registered. Log in instead."},
        )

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
    user = load_user(conn, row) if row else None  # acts as their default role: the one they used last
    # One message for "no such account" and "wrong password": telling them
    # apart would let anyone check which students have accounts.
    if user is None or not user.check_password(password):
        _failed_logins.setdefault(email, deque()).append(time.monotonic())
        raise AuthenticationError("That e-mail and password don't match an account.")
    if not user.is_active:
        raise AuthenticationError("This account has been deactivated. Please see the student services office.")
    _failed_logins.pop(email, None)
    return user


def add_role(conn, user, role):
    """Give a student's account its other role: a tutee also tutors, or a tutor also gets help."""
    if user.role_to_add() is None:
        raise PermissionDenied("Coordinator accounts can't add a tutee or tutor role. Use a student account for that.")
    if role not in SELF_SIGNUP_ROLES or role == user.role:
        raise ValidationError("Please fix the highlighted fields.", {"role": f"You can add the {user.role_to_add()} role."})
    if role in user.roles:
        raise ConflictError(f"This account is already a {role}.")
    with transaction(conn):
        conn.execute("INSERT INTO user_roles (user_id, role, added_at) VALUES (?, ?, ?)", (user.id, role, stamp()))
        audit.record(conn, user.id, "user.add_role", f"user:{user.id}", {"role": role})
    return get_user(conn, user.id, acting_as=user.role)


def switch_role(conn, user, role):
    """Act as another role this account holds. It also becomes where the next log-in lands."""
    if role not in ROLES:
        raise ValidationError("Please fix the highlighted fields.", {"role": "Choose tutee, tutor or coordinator."})
    if role not in user.roles:
        raise PermissionDenied(f"This account isn't a {role}.")
    with transaction(conn):
        conn.execute("UPDATE users SET role = ? WHERE id = ?", (role, user.id))
    return get_user(conn, user.id, acting_as=role)


def list_users(conn, role=None, search=""):
    sql = "SELECT * FROM users"
    clauses, params = [], []
    if role:
        if role not in ROLES:
            raise ValidationError(f"Role must be one of: {', '.join(ROLES)}.")
        clauses.append("id IN (SELECT user_id FROM user_roles WHERE role = ?)")
        params.append(role)
    if search:
        clauses.append("(full_name LIKE ? OR email LIKE ?)")
        like = f"%{search}%"
        params += [like, like]
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY role, full_name"
    return [load_user(conn, row) for row in query_all(conn, sql, params)]


def role_counts(conn):
    """Accounts holding each role. A student who is both counts once in each."""
    return {row["role"]: row["n"] for row in query_all(conn, "SELECT role, COUNT(*) AS n FROM user_roles GROUP BY role")}


def update_user(conn, actor, user_id, data):
    """Coordinator account management: name, e-mail, program, year level,
    active/inactive, and optionally a new password (typed twice).

    A blank password keeps the current one. A new password logs that person
    out of every browser (see app.py, _load_user), except the coordinator's
    own when they change their own.
    """
    user = get_user(conn, user_id)
    form = Form(data)
    full_name = form.name("full_name", "Full name")
    email = form.email() if data.get("email") not in (None, "") else user.email
    program = form.text("program", "Program", min_len=0, max_len=60, required=False)
    year_level = form.integer("year_level", "Year level", minimum=1, maximum=5, required=False)
    is_active = data.get("is_active", user.is_active)
    if not isinstance(is_active, bool):
        form.error("is_active", "Active must be true or false.")
    new_password = data.get("password") or ""
    confirm = data.get("password_confirm") or ""
    if new_password or confirm:
        if not new_password:
            form.error("password", "Type the new password here too.")
        else:
            form.password("password")
            if confirm != new_password:
                form.error("password_confirm", "The two passwords don't match.")
    form.check()
    if user.id == actor.id and not is_active:
        raise ConflictError("You can't deactivate your own account.")
    if email != user.email and query_one(conn, "SELECT 1 FROM users WHERE email = ? AND id != ?", (email, user_id)):
        raise ConflictError("Another account already uses that e-mail.", {"email": "Already used by another account."})

    with transaction(conn):
        conn.execute(
            "UPDATE users SET full_name = ?, email = ?, program = ?, year_level = ?, is_active = ? WHERE id = ?",
            (full_name, email, program or "", year_level, int(is_active), user_id),
        )
        if new_password:
            conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (User.hash_password(new_password), user_id))
        # The audit entry says THAT the password changed, never what it is.
        audit.record(conn, actor.id, "user.update", f"user:{user_id}", {"is_active": is_active, "password_changed": bool(new_password)})
    return get_user(conn, user_id)
