"""PeerHours: peer tutoring matching and service-hours log.

Start it either way (both open http://127.0.0.1:5000):
    python app.py          (python3 app.py also works: it switches to .venv itself)
    flask --app app run --debug
In production Railway runs:  gunicorn app:app
"""

import logging
import os
import sys
from pathlib import Path

# Started with the computer's own Python (`python3 app.py`) instead of the
# project's virtual environment? Flask is only installed inside .venv, so
# run this same file again with .venv's Python. Then `python3 app.py` works
# without typing `source .venv/bin/activate` first.
_VENV = Path(__file__).resolve().with_name(".venv")
_VENV_PYTHON = _VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
if __name__ == "__main__" and sys.prefix == sys.base_prefix and _VENV_PYTHON.exists():
    os.execv(str(_VENV_PYTHON), [str(_VENV_PYTHON), *sys.argv])

try:
    from flask import Flask, g, jsonify, render_template, request, session
except ModuleNotFoundError:
    sys.exit(
        "Flask isn't installed for this Python. Set the project up once:\n"
        "    python3 -m venv .venv\n"
        "    source .venv/bin/activate        (Windows: .venv\\Scripts\\activate)\n"
        "    pip install -r requirements.txt\n"
        "then run:  python app.py"
    )
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from config import Config
from db import close_db, connect, get_db, init_schema, query_one
from errors import ApiError
from services.users import load_user
from routes.api import api
from routes.pages import pages

log = logging.getLogger("peerhours")


def create_app(overrides=None):
    """Build the app. Tests pass overrides (a temporary database, TESTING=True)."""
    app = Flask(__name__)
    app.config.from_object(Config)
    if overrides:
        app.config.update(overrides)

    # Railway sits in front of the app as a proxy. Trusting one hop lets
    # Flask see the real scheme (https) and the visitor's address.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    _prepare_database(app)
    app.teardown_appcontext(close_db)
    app.before_request(_load_user)
    app.before_request(_block_cross_site_writes)
    app.after_request(_security_headers)
    app.register_blueprint(api)
    app.register_blueprint(pages)
    _register_error_handlers(app)

    @app.context_processor
    def inject_user():
        return {"current_user": g.get("user")}

    return app


def _prepare_database(app):
    conn = connect(app.config["DATABASE_PATH"])
    try:
        init_schema(conn)
        empty = query_one(conn, "SELECT COUNT(*) AS n FROM users")["n"] == 0
        # First deploy: a brand-new volume has an empty database. Seeding it
        # here means the live site is never empty in front of the panel.
        if empty and app.config["AUTO_SEED"] and not app.config["TESTING"]:
            from scripts.seed import seed

            log.warning("Database is empty: loading sample data.")
            seed(conn)
    finally:
        conn.close()


def _load_user():
    g.user = None
    user_id = session.get("user_id")
    if user_id is None:
        return
    row = query_one(get_db(), "SELECT * FROM users WHERE id = ?", (user_id,))
    if row is None or not row["is_active"]:
        session.clear()  # deleted or deactivated: their old cookie stops working at once
        return
    user = load_user(get_db(), row, session.get("role"))  # the role chosen in this browser
    if session.get("pw") != user.password_fingerprint():
        session.clear()  # the password was changed since this browser logged in
        return
    g.user = user


def _block_cross_site_writes():
    """Refuse writes that a browser says came from another website.

    The session cookie is SameSite=Lax, so browsers already leave it off
    cross-site POSTs. This is a second lock: if an Origin header is present
    on a write, it must be ours. Tools like Postman send no Origin and are
    unaffected.
    """
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        origin = request.headers.get("Origin")
        if origin and origin != request.host_url.rstrip("/"):
            return jsonify(error="Cross-site request refused."), 403
    return None


def _security_headers(response):
    # Content-Security-Policy: scripts, styles, fonts and images may only
    # come from this site. All fonts and scripts are self-hosted and there
    # is no inline <script>, so an injected script tag would not run.
    # 'unsafe-inline' is NOT allowed for styles either; the pipeline and
    # architecture diagrams are drawn with classes, not style attributes.
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; "
        "connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'self'; object-src 'none'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"  # don't guess a file is a script
    response.headers["X-Frame-Options"] = "DENY"  # no one may put PeerHours in a frame (click-jacking)
    response.headers["Referrer-Policy"] = "same-origin"  # page URLs never leak to other sites
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if request.is_secure:
        # Only over HTTPS: sending it on localhost would make browsers refuse plain-http development.
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    if request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"  # personal data must not sit in shared caches
    return response


def _wants_json():
    return request.path.startswith("/api/")


def _register_error_handlers(app):
    @app.errorhandler(ApiError)
    def handle_api_error(error):
        if _wants_json():
            return jsonify(error.to_dict()), error.status
        return render_template("error.html", status=error.status, message=error.message), error.status

    @app.errorhandler(HTTPException)
    def handle_http_error(error):
        messages = {
            404: "We couldn't find that page.",
            405: f"{request.method} isn't allowed here.",
            413: "That request is too large.",
        }
        message = messages.get(error.code, error.description)
        if _wants_json():
            if error.code == 404:
                message = f"No API endpoint {request.method} {request.path}."
            return jsonify(error=message), error.code
        return render_template("error.html", status=error.code, message=message), error.code

    @app.errorhandler(Exception)
    def handle_unexpected(error):
        # A bug. The details go to the server log; the visitor gets a
        # plain message, never a stack trace or SQL.
        log.exception("Unhandled error on %s %s", request.method, request.path)
        message = "Something went wrong on our side. Please try again."
        if _wants_json():
            return jsonify(error=message), 500
        return render_template("error.html", status=500, message=message), 500


app = create_app()

if __name__ == "__main__":
    # Railway (and similar hosts) tell us the port; locally it is 5000.
    port = int(os.getenv("PORT", "5000"))
    host = "0.0.0.0" if os.getenv("PORT") else "127.0.0.1"
    app.run(host=host, port=port, debug=os.getenv("FLASK_DEBUG") == "1")
