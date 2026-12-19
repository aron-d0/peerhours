"""HTML pages. They are thin: the server sends the page, and the page's
JavaScript loads and changes data through the /api routes."""

from flask import Blueprint, abort, g, redirect, render_template, request, send_from_directory

from config import BASE_DIR
from db import get_db, query_one
from datetime import timedelta

from models.request import BOOK_AHEAD_DAYS, CAMPUS_CLOSE, CAMPUS_OPEN, DURATION_MAX, DURATION_MIN, DURATION_STEP
from pipeline.run import STAGES, last_run
from services import hours_service, payments, pricing, subjects, users
from services.timeutil import format_clock, format_time, today

from .helpers import page_login_required

pages = Blueprint("pages", __name__)
DOCS_DIR = BASE_DIR / "docs"


def _safe_next(target):
    # Only follow same-site paths ("/tutor"), never "//evil.example" or a full URL.
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return None


@pages.get("/")
def home():
    conn = get_db()
    counts = users.role_counts(conn)
    total_minutes = query_one(conn, "SELECT COALESCE(SUM(minutes), 0) AS m FROM session_logs WHERE counted = 1")["m"]
    return render_template(
        "home.html",
        counts=counts,
        subject_count=query_one(conn, "SELECT COUNT(*) AS n FROM subjects")["n"],
        total_hours=total_minutes // 60,
        rate_label=pricing.rate_info(conn)["label"],
    )


@pages.get("/login")
def login():
    if g.user:
        return redirect(g.user.home_path())
    return render_template("login.html", next_path=_safe_next(request.args.get("next")) or "")


@pages.get("/register")
def register():
    if g.user:
        return redirect(g.user.home_path())
    return render_template("register.html", role=request.args.get("role", "tutee"))


@pages.get("/app")
@page_login_required()
def app_home():
    return redirect(g.user.home_path())  # each role class knows its own home page


@pages.get("/tutee")
@page_login_required("tutee")
def tutee():
    current = today()
    first_day = current + timedelta(days=1)
    if first_day.weekday() == 6:  # the tutoring center is closed on Sundays
        first_day += timedelta(days=1)
    return render_template(
        "tutee.html",
        today=current.isoformat(),
        first_day=first_day.isoformat(),
        last_day=(current + timedelta(days=BOOK_AHEAD_DAYS)).isoformat(),
        # Start times the campus allows, every 15 minutes, so nobody has to type a time.
        start_times=[(format_clock(m), format_time(m)) for m in range(CAMPUS_OPEN, CAMPUS_CLOSE - DURATION_MIN + 1, 15)],
        durations=range(DURATION_MIN, DURATION_MAX + 1, DURATION_STEP),
        hourly_rate=pricing.hourly_rate(get_db()),
        payment_mode=payments.mode(),
    )


@pages.get("/tutor")
@page_login_required("tutor")
def tutor():
    return render_template("tutor.html")


@pages.get("/coordinator")
@page_login_required("coordinator")
def coordinator():
    return render_template("coordinator.html")


@pages.get("/calendar")
@page_login_required()
def general_calendar():
    return render_template("calendar.html", today=today().isoformat())


@pages.get("/pay/<int:payment_id>")
@page_login_required("tutee")
def simulated_checkout(payment_id):
    """Stands in for Xendit's checkout page when no Xendit key is set."""
    payment = payments.checkout(get_db(), g.user, payment_id)
    return render_template("pay.html", payment=payment)


@pages.get("/certificate/<int:tutor_id>")
@page_login_required("coordinator")
def certificate(tutor_id):
    found = hours_service.summaries(get_db(), tutor_id)
    if not found or not found[0].has_certificate:
        abort(404)
    return render_template("certificate.html", summary=found[0].to_dict(), issued=today())


@pages.get("/pipeline")
def pipeline():
    run = last_run(get_db())
    return render_template("pipeline.html", run=run, stages=STAGES)


@pages.get("/subjects")
def subject_catalog():
    return render_template("subjects.html", subjects=subjects.list_subjects(get_db()))


@pages.get("/compare")
def compare():
    return render_template("compare.html")


# The architecture page is kept in docs/ (the course asks for it there) and
# served by the app as well, so the same file is the repo copy and the live one.
@pages.get("/architecture")
def architecture():
    return send_from_directory(DOCS_DIR, "architecture.html")


@pages.get("/architecture.css")
def architecture_css():
    return send_from_directory(DOCS_DIR, "architecture.css")


@pages.get("/architecture.js")
def architecture_js():
    return send_from_directory(DOCS_DIR, "architecture.js")
