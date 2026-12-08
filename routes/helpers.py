"""Shared bits for the route modules: the current user and role checks."""

from functools import wraps

from flask import g, redirect, request, url_for

from errors import AuthenticationError, PermissionDenied, ValidationError
from services.text import clean_payload


def json_body():
    """The request's JSON body, cleaned. A missing or broken body is a 400, not a crash."""
    data = request.get_json(silent=True)
    if data is None:
        raise ValidationError("The request body must be JSON (Content-Type: application/json).")
    return clean_payload(data)


def api_login_required(*roles):
    """For /api routes: 401 if not logged in, 403 if the role isn't allowed."""

    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if g.user is None:
                raise AuthenticationError("Please log in first.")
            if roles and g.user.role not in roles:
                raise PermissionDenied(f"This is only for {' or '.join(r + 's' for r in roles)}.")
            return view(*args, **kwargs)

        return wrapper

    return decorator


def page_login_required(*roles):
    """For pages: send visitors to the log-in page, and people of another role to their own home."""

    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if g.user is None:
                return redirect(url_for("pages.login", next=request.path))
            if roles and g.user.role not in roles:
                return redirect(g.user.home_path())
            return view(*args, **kwargs)

        return wrapper

    return decorator
