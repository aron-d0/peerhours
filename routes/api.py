"""The REST API. Every route lives under /api and speaks JSON.

Status codes used: 200 OK, 201 created, 204 deleted (no body), 400 bad
input, 401 not logged in, 403 not allowed, 404 not found, 409 clashes
with saved data, 429 too many tries, 500 our bug. Every error has the
same shape: {"error": "message"} (plus "fields" for form errors).
"""

from flask import Blueprint, current_app, g, jsonify, request, session

from db import get_db, query_one
from errors import NotFound, ValidationError
from pipeline.run import last_run, run_pipeline
from services import calendar, hours_service, payments, pricing, requests_service, subjects, tutors, users
from services.holidays import holidays_for
from services.timeutil import today

from .helpers import api_login_required, json_body

api = Blueprint("api", __name__, url_prefix="/api")


def _login(user):
    session.clear()  # a fresh session on log-in prevents session fixation
    session["user_id"] = user.id
    session["role"] = user.role
    session["pw"] = user.password_fingerprint()
    session.permanent = True


# ---- Auth -------------------------------------------------------------------

@api.post("/auth/register")
def register():
    user = users.register(get_db(), json_body())
    _login(user)
    return jsonify(user=user.to_dict(), redirect=user.home_path()), 201


@api.post("/auth/login")
def login():
    user = users.login(get_db(), json_body())
    _login(user)
    return jsonify(user=user.to_dict(), redirect=user.home_path())


@api.post("/auth/logout")
def logout():
    session.clear()
    return "", 204


@api.get("/auth/me")
@api_login_required()
def me():
    return jsonify(user=g.user.to_dict())


@api.post("/auth/me/roles")
@api_login_required("tutee", "tutor")
def add_my_role():
    """A tutee also becomes a tutor (or the other way round) on the same account."""
    role = json_body().get("role")
    user = users.add_role(get_db(), g.user, role)
    return jsonify(user=user.to_dict()), 201


@api.put("/auth/me/role")
@api_login_required()
def switch_my_role():
    """Act as another role the account holds; the page then opens that role's dashboard."""
    user = users.switch_role(get_db(), g.user, json_body().get("role"))
    session["role"] = user.role
    return jsonify(user=user.to_dict(), redirect=user.home_path())


# ---- Subjects ---------------------------------------------------------------

@api.get("/subjects")
def list_subjects():
    return jsonify(subjects=subjects.list_subjects(get_db()))


@api.post("/subjects")
@api_login_required("coordinator")
def create_subject():
    return jsonify(subject=subjects.create_subject(get_db(), g.user, json_body())), 201


@api.get("/subjects/<int:subject_id>")
def get_subject(subject_id):
    return jsonify(subject=subjects.get_subject(get_db(), subject_id))


@api.put("/subjects/<int:subject_id>")
@api_login_required("coordinator")
def update_subject(subject_id):
    return jsonify(subject=subjects.update_subject(get_db(), g.user, subject_id, json_body()))


@api.delete("/subjects/<int:subject_id>")
@api_login_required("coordinator")
def delete_subject(subject_id):
    subjects.delete_subject(get_db(), g.user, subject_id)
    return "", 204


# ---- Tutors and matching ----------------------------------------------------

@api.get("/tutors")
@api_login_required()
def list_tutors():
    subject_id = request.args.get("subject_id", type=int)
    return jsonify(tutors=tutors.list_tutors(get_db(), subject_id))


@api.get("/tutors/<int:tutor_id>")
@api_login_required()
def get_tutor(tutor_id):
    return jsonify(tutor=tutors.get_tutor(get_db(), tutor_id))


@api.put("/tutors/me")
@api_login_required("tutor")
def update_my_profile():
    return jsonify(tutor=tutors.update_own_profile(get_db(), g.user, json_body()))


@api.get("/matches")
@api_login_required("tutee")
def matches():
    found = requests_service.preview_matches(get_db(), g.user, request.args)
    return jsonify(matches=found, count=len(found))


# ---- Requests (the main workflow) -------------------------------------------

@api.get("/requests")
@api_login_required()
def list_requests():
    return jsonify(requests=requests_service.list_requests(get_db(), g.user, request.args.get("status")))


@api.post("/requests")
@api_login_required("tutee")
def create_request():
    return jsonify(request=requests_service.create_request(get_db(), g.user, json_body())), 201


@api.get("/requests/<int:request_id>")
@api_login_required()
def get_request(request_id):
    return jsonify(request=requests_service.get_request(get_db(), g.user, request_id))


@api.put("/requests/<int:request_id>")
@api_login_required("tutee")
def edit_request(request_id):
    return jsonify(request=requests_service.edit_request(get_db(), g.user, request_id, json_body()))


@api.delete("/requests/<int:request_id>")
@api_login_required()
def delete_request(request_id):
    requests_service.delete_request(get_db(), g.user, request_id)
    return "", 204


@api.put("/requests/<int:request_id>/status")
@api_login_required()
def change_status(request_id):
    return jsonify(request=requests_service.change_status(get_db(), g.user, request_id, json_body()))


@api.post("/requests/<int:request_id>/log")
@api_login_required("tutor")
def log_hours(request_id):
    return jsonify(request=requests_service.log_hours(get_db(), g.user, request_id, json_body())), 201


# ---- Calendar ---------------------------------------------------------------

@api.get("/calendar")
@api_login_required()
def general_calendar():
    """Holidays, tutors' free times and your sessions for ?view=week|month&from=&to= (filters: subject_id, tutor_id)."""
    return jsonify(calendar.build_calendar(get_db(), g.user, request.args))


# ---- Payments -----------------------------------------------------------------

@api.get("/rate")
@api_login_required()
def get_rate():
    return jsonify(pricing.rate_info(get_db()))


@api.put("/rate")
@api_login_required("coordinator")
def set_rate():
    return jsonify(pricing.set_hourly_rate(get_db(), g.user, json_body()))


@api.post("/requests/<int:request_id>/payments")
@api_login_required("tutee")
def start_payment(request_id):
    """Open a checkout for a scheduled session. The amount is the request's saved price."""
    return jsonify(payments.start(get_db(), g.user, request_id, request.host_url)), 201


@api.get("/payments")
@api_login_required("coordinator")
def payments_overview():
    return jsonify(payments.overview(get_db()))


@api.post("/payments/<int:payment_id>/sync")
@api_login_required("tutee", "coordinator")
def sync_payment(payment_id):
    """Ask Xendit for the invoice's real status (used on return from the checkout page)."""
    return jsonify(payment=payments.sync(get_db(), g.user, payment_id))


@api.post("/payments/<int:payment_id>/simulate")
@api_login_required("tutee")
def simulate_payment(payment_id):
    """The simulated checkout's Pay / Fail buttons. Off whenever Xendit is configured."""
    return jsonify(payment=payments.complete_simulated(get_db(), g.user, payment_id, json_body()))


@api.put("/payments/<int:payment_id>/refunded")
@api_login_required("coordinator")
def mark_refunded(payment_id):
    return jsonify(payment=payments.mark_refunded(get_db(), g.user, payment_id))


# ---- Hours and certificates -------------------------------------------------

@api.get("/hours")
@api_login_required("tutor", "coordinator")
def hours():
    conn = get_db()
    if g.user.role == "tutor":
        summary = hours_service.summaries(conn, g.user.id)[0]
        return jsonify(summary=summary.to_dict(), logs=hours_service.recent_logs(conn, g.user.id))
    return jsonify(tutors=[s.to_dict() for s in hours_service.summaries(conn)])


@api.get("/certificates")
@api_login_required("coordinator")
def certificates():
    return jsonify(tutors=hours_service.certificate_list(get_db()))


# ---- Coordinator tools ------------------------------------------------------

@api.get("/users")
@api_login_required("coordinator")
def list_users():
    found = users.list_users(get_db(), request.args.get("role") or None, (request.args.get("q") or "").strip()[:60])
    return jsonify(users=[u.to_dict() for u in found], counts=users.role_counts(get_db()))


@api.put("/users/<int:user_id>")
@api_login_required("coordinator")
def update_user(user_id):
    user = users.update_user(get_db(), g.user, user_id, json_body())
    if user.id == g.user.id:
        session["pw"] = user.password_fingerprint()  # changing your own password keeps you logged in here
    return jsonify(user=user.to_dict())


@api.get("/outbox")
@api_login_required("coordinator")
def outbox():
    return jsonify(messages=hours_service.outbox(get_db()))


@api.get("/audit")
@api_login_required("coordinator")
def audit_log():
    return jsonify(entries=hours_service.audit_entries(get_db()))


# ---- Pipeline ---------------------------------------------------------------

@api.get("/pipeline/runs/latest")
def pipeline_latest():
    run = last_run(get_db())
    if run is None:
        raise NotFound("The pipeline hasn't run yet.")
    return jsonify(run=run)


@api.post("/pipeline/runs")
@api_login_required("coordinator")
def pipeline_run():
    run_pipeline(get_db())
    return jsonify(run=last_run(get_db())), 201


# ---- External API (Nager.Date) and health ------------------------------------

@api.get("/holidays")
def holidays():
    """One year's holidays (?year=2027), or by default the next ones from today."""
    year = request.args.get("year", type=int)
    if year is not None:
        if not 2000 <= year <= 2100:
            raise ValidationError("Year must be between 2000 and 2100.")
        source, items = holidays_for(year)
    else:
        # Near the end of the year only a few remain, so look into next year too.
        current = today()
        source_now, this_year = holidays_for(current.year)
        source_next, next_year = holidays_for(current.year + 1)
        source = "api" if source_now == source_next == "api" else "fallback"
        items = [item for item in this_year + next_year if item["date"] >= current.isoformat()][:12]
    return jsonify(
        source=source,
        message=None if source == "api" else "The holiday service is unavailable right now; showing fixed-date holidays only.",
        holidays=items,
    )


@api.get("/health")
def health():
    query_one(get_db(), "SELECT 1")
    return jsonify(status="ok", date=today().isoformat(), testing=current_app.config["TESTING"])
