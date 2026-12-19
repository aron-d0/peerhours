"""Load sample data:  python -m scripts.seed

Safe to run again: it empties the tables and rebuilds everything. All
people are made up; every e-mail ends in @peerhours.test (a domain that
can't receive mail). Passwords are hashed like any real sign-up.

What it creates (dates are relative to the day it runs):
- 26 subjects, several in prerequisite chains
- 25 tutees, 22 tutors, 20 coordinators (one per college office)
- tutors' subjects and weekly free times
- about 8 weeks of past sessions (mostly confirmed, some waiting,
  disputed, declined, cancelled, no-show) and 3 weeks of upcoming ones
- a payment for every session that got past "scheduled" (the tutor
  can only log a paid one), most upcoming scheduled ones, and a few
  refunds for paid sessions that were then cancelled
- earlier-term hours for tutors, so the certificate list has people on it
- one pipeline run importing data/raw/paper_session_logs.csv
"""

import random
import sys
from datetime import date, timedelta

from config import Config
from db import connect, init_schema, transaction
from models.user import User
from services.holidays import holidays_for
from services.pricing import DEFAULT_HOURLY_RATE, price_for
from services.timeutil import today

DEMO_PASSWORDS = {"tutee": "tutee1234", "tutor": "tutor1234", "coordinator": "coord1234"}
# The three demo log-ins carry the usual Filipino placeholder names, so nobody
# mistakes them for a real student. No generated account reuses them.
DEMO_ACCOUNTS = (
    ("tutee", "Juan Dela Cruz", "tutee@peerhours.test", "BS Information Technology", 1),
    ("tutor", "Maria Santos", "tutor@peerhours.test", "BS Computer Science", 4),
    ("coordinator", "Pedro Reyes", "coordinator@peerhours.test", "Student Services Office", None),
)

# (code, title, prerequisite code)
SUBJECTS = (
    ("IT101", "Introduction to Computing", None),
    ("CC101", "Computer Programming 1", None),
    ("CC102", "Computer Programming 2", "CC101"),
    ("CC103", "Data Structures and Algorithms", "CC102"),
    ("CC104", "Information Management", "CC102"),
    ("CC105", "Applications Development", "CC104"),
    ("IT201", "Web Systems and Technologies 1", "CC101"),
    ("IT202", "Web Systems and Technologies 2", "IT201"),
    ("IT203", "Networking 1", "IT101"),
    ("IT204", "Networking 2", "IT203"),
    ("MATH101", "College Algebra", None),
    ("MATH102", "Plane Trigonometry", "MATH101"),
    ("MATH103", "Calculus 1", "MATH102"),
    ("MATH104", "Calculus 2", "MATH103"),
    ("MATH105", "Discrete Mathematics", "MATH101"),
    ("STAT101", "Statistics and Probability", "MATH101"),
    ("PHYS101", "Physics 1", "MATH102"),
    ("PHYS102", "Physics 2", "PHYS101"),
    ("CHEM101", "General Chemistry", None),
    ("ACC101", "Fundamentals of Accounting", None),
    ("ACC102", "Financial Accounting", "ACC101"),
    ("ECON101", "Principles of Economics", None),
    ("ENG101", "Purposive Communication", None),
    ("ENG102", "Technical Writing", "ENG101"),
    ("FIL101", "Kontekstwalisadong Komunikasyon sa Filipino", None),
    ("HIST101", "Readings in Philippine History", None),
)

FIRST_NAMES = (
    "Andrea", "Miguel", "Jasmine", "Carlo", "Patricia", "Joshua", "Nicole", "Rafael", "Kristine", "Gabriel",
    "Angelica", "Mark", "Danica", "Jerome", "Camille", "Ivan", "Hannah", "Lorenzo", "Bianca", "Christian",
    "Erika", "Jericho", "Trisha", "Kenneth", "Alyssa", "Vincent", "Shaira", "Adrian", "Monica", "Bryan",
    "Rhea", "Dominic", "Faith", "Ryan", "Joanna", "Neil", "Clarisse", "Aldrin", "Mae", "Francis",
    "Katrina", "Jomar", "Pauline", "Lance", "Sofia", "Emmanuel", "Ella", "Renz", "Diana", "Arvin",
    "Grace", "Harold", "Iris", "Jayson", "Leah", "Marvin", "Nina", "Oscar", "Precious", "Ramon",
    "Sheila", "Tristan", "Ysabel", "Zandro", "Abigail", "Benedict", "Cherry", "Darwin",
)
LAST_NAMES = (
    "Santos", "Reyes", "Cruz", "Bautista", "Garcia", "Mendoza", "Torres", "Flores", "Ramos", "Aquino",
    "Castillo", "Navarro", "Dela Cruz", "Gonzales", "Fernandez", "Lopez", "Domingo", "Rivera", "Soriano", "Manalo",
    "Pascual", "Salazar", "Valdez", "Mercado", "Aguilar", "Cabrera", "De Guzman", "Estrada", "Ferrer", "Ignacio",
    "Javier", "Lim", "Macaraeg", "Nieves", "Padilla", "Quinto", "Rosario", "Tolentino", "Umali", "Vergara",
)
PROGRAMS = (
    "BS Information Technology", "BS Computer Science", "BS Civil Engineering", "BS Accountancy",
    "BS Secondary Education (Math)", "BS Nursing", "BS Biology", "BS Business Administration",
)
COLLEGE_OFFICES = (
    "College of Computing", "College of Engineering", "College of Education", "College of Business",
    "College of Nursing", "College of Arts and Sciences", "Graduate School", "Senior High School",
    "Alaminos Campus", "Asingan Campus", "Bayambang Campus", "Binmaley Campus", "Infanta Campus",
    "Lingayen Campus", "San Carlos Campus", "Sta. Maria Campus", "Urdaneta Campus", "Guidance Office",
    "Office of Student Affairs", "Scholarship Office",
)
# What tutors list, by program. Their prerequisites come free via matching.
TUTOR_SUBJECT_POOLS = {
    "BS Computer Science": ("CC103", "CC104", "MATH105", "CC105", "IT202"),
    "BS Information Technology": ("IT202", "CC104", "IT204", "CC102", "CC105"),
    "BS Civil Engineering": ("MATH104", "PHYS102", "STAT101", "MATH103"),
    "BS Accountancy": ("ACC102", "ECON101", "STAT101"),
    "BS Secondary Education (Math)": ("MATH104", "MATH105", "STAT101", "MATH103"),
    "BS Biology": ("CHEM101", "PHYS101", "STAT101"),
}
TUTOR_PROGRAMS = tuple(TUTOR_SUBJECT_POOLS)
TOPICS = {
    "CC101": ("loops and if-statements", "functions and parameters", "reading input and printing output"),
    "CC102": ("classes and objects", "file handling", "inheritance"),
    "CC103": ("linked lists", "recursion problems", "sorting algorithms", "stacks and queues"),
    "CC104": ("SQL joins", "normalization up to 3NF", "ER diagrams"),
    "CC105": ("project structure", "connecting to a database"),
    "IT201": ("CSS layout", "HTML forms"),
    "IT202": ("fetch and JSON", "sessions and log-in"),
    "IT203": ("subnetting", "the OSI model"),
    "IT204": ("routing tables", "VLANs"),
    "MATH101": ("factoring", "word problems", "functions"),
    "MATH102": ("identities", "solving triangles"),
    "MATH103": ("limits", "derivatives", "chain rule"),
    "MATH104": ("integration by parts", "areas between curves"),
    "MATH105": ("proofs by induction", "set theory", "truth tables"),
    "STAT101": ("hypothesis testing", "normal distribution", "computing the standard deviation"),
    "PHYS101": ("free-body diagrams", "projectile motion"),
    "PHYS102": ("circuits", "electric fields"),
    "CHEM101": ("stoichiometry", "balancing equations"),
    "ACC101": ("the accounting equation", "journal entries"),
    "ACC102": ("adjusting entries", "the worksheet", "financial statements"),
    "ECON101": ("supply and demand graphs", "elasticity"),
    "ENG101": ("outlining an essay", "presentation practice"),
    "ENG102": ("writing a user manual", "lab report format"),
    "FIL101": ("pagsulat ng sanaysay",),
    "HIST101": ("primary sources", "reaction paper"),
    "IT101": ("number systems", "parts of a computer"),
}
# Availability templates: (weekday, start minute, end minute). 0 = Monday.
WINDOW_CHOICES = (
    (0, 13 * 60, 16 * 60), (1, 8 * 60, 11 * 60), (1, 14 * 60, 17 * 60), (2, 9 * 60, 12 * 60),
    (2, 13 * 60, 15 * 60), (3, 10 * 60, 12 * 60), (3, 15 * 60, 18 * 60), (4, 8 * 60, 10 * 60),
    (4, 13 * 60, 17 * 60), (5, 8 * 60, 12 * 60), (0, 8 * 60, 10 * 60), (5, 13 * 60, 16 * 60),
)

TABLES = ("pipeline_rejections", "pipeline_stage_runs", "pipeline_runs", "outbox", "audit_log", "payments", "settings",
          "session_logs", "requests", "availability", "tutor_subjects", "subjects", "user_roles", "users")


def _people(rng, count, used):
    people = []
    while len(people) < count:
        first, last = rng.choice(FIRST_NAMES), rng.choice(LAST_NAMES)
        if (first, last) in used:
            continue
        used.add((first, last))
        people.append((first, last))
    return people


def _email(first, last):
    return f"{first}.{last}".lower().replace(" ", "") + "@peerhours.test"


def seed(conn, *, run_import=True, quiet=True):
    rng = random.Random(13)  # fixed seed: the same sample data every time
    holiday_dates = set()
    for year in {today().year - 1, today().year, today().year + 1}:
        _source, items = holidays_for(year)
        holiday_dates.update(item["date"] for item in items)

    with transaction(conn):
        for table in TABLES:
            conn.execute(f"DELETE FROM {table}")  # table names come from the constant above, never from input

        subject_ids = {}
        for code, title, _prereq in SUBJECTS:
            subject_ids[code] = conn.execute("INSERT INTO subjects (code, title) VALUES (?, ?)", (code, title)).lastrowid
        for code, _title, prereq in SUBJECTS:
            if prereq:
                conn.execute("UPDATE subjects SET prerequisite_id = ? WHERE id = ?", (subject_ids[prereq], subject_ids[code]))

        # Hashed per user (each gets its own random salt), exactly like a real sign-up.
        def add_user(role, name, email, program, year):
            return conn.execute(
                "INSERT INTO users (role, full_name, email, password_hash, program, year_level) VALUES (?, ?, ?, ?, ?, ?)",
                (role, name, email, User.hash_password(DEMO_PASSWORDS[role]), program, year),
            ).lastrowid

        used = {tuple(name.split(" ", 1)) for _r, name, *_ in DEMO_ACCOUNTS}
        ids = {"tutee": [], "tutor": [], "coordinator": []}
        tutor_programs = {}
        for role, name, email, program, year in DEMO_ACCOUNTS:
            user_id = add_user(role, name, email, program, year)
            ids[role].append(user_id)
            if role == "tutor":
                tutor_programs[user_id] = program

        for first, last in _people(rng, 24, used):
            ids["tutee"].append(add_user("tutee", f"{first} {last}", _email(first, last), rng.choice(PROGRAMS), rng.randint(1, 2)))
        for first, last in _people(rng, 21, used):
            program = rng.choice(TUTOR_PROGRAMS)
            user_id = add_user("tutor", f"{first} {last}", _email(first, last), program, rng.randint(3, 4))
            ids["tutor"].append(user_id)
            tutor_programs[user_id] = program
        for office, (first, last) in zip(COLLEGE_OFFICES[1:], _people(rng, 19, used)):
            ids["coordinator"].append(add_user("coordinator", f"{first} {last}", _email(first, last), office, None))

        # Tutor subjects and free times.
        tutor_subjects, tutor_windows = {}, {}
        for tutor_id in ids["tutor"]:
            pool = TUTOR_SUBJECT_POOLS[tutor_programs[tutor_id]]
            chosen = sorted(set(rng.sample(pool, k=min(len(pool), rng.randint(2, 3)))))
            windows = sorted(rng.sample(WINDOW_CHOICES, k=rng.randint(3, 5)))
            # Drop a window that overlaps an earlier one on the same day.
            kept = []
            for window in windows:
                if not any(w[0] == window[0] and window[1] < w[2] and w[1] < window[2] for w in kept):
                    kept.append(window)
            tutor_subjects[tutor_id], tutor_windows[tutor_id] = chosen, kept
            conn.executemany("INSERT INTO tutor_subjects (tutor_id, subject_id) VALUES (?, ?)", [(tutor_id, subject_ids[c]) for c in chosen])
            conn.executemany(
                "INSERT INTO availability (tutor_id, weekday, start_minute, end_minute) VALUES (?, ?, ?, ?)",
                [(tutor_id, *window) for window in kept],
            )
        conn.execute("UPDATE users SET bio = ? WHERE id = ?", ("4th-year CS. Patient with beginners; bring your code and error messages.", ids["tutor"][0]))

        _seed_sessions(conn, rng, ids, tutor_subjects, tutor_windows, subject_ids, holiday_dates)
        _seed_payments(conn)
        _seed_earlier_terms(conn, rng, ids["tutor"], tutor_subjects, subject_ids, ids["tutee"])

    if run_import:
        from pipeline.run import run_pipeline

        run_pipeline(conn)
    if not quiet:
        counts = {table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in reversed(TABLES)}
        roles = dict(conn.execute("SELECT role, COUNT(*) FROM users GROUP BY role").fetchall())
        print("Sample data loaded.")
        print("Users by role:", ", ".join(f"{role} {n}" for role, n in roles.items()))
        print("Rows per table:", ", ".join(f"{table} {n}" for table, n in counts.items()))
        print("\nDemo log-ins:")
        for role, _name, email, *_ in DEMO_ACCOUNTS:
            print(f"  {role:<12} {email:<28} {DEMO_PASSWORDS[role]}")


def _seed_sessions(conn, rng, ids, tutor_subjects, tutor_windows, subject_ids, holiday_dates):
    """Past and upcoming requests that never double-book anyone."""
    start_day = today() - timedelta(days=56)
    busy = {}  # (person id, date) -> [(start, end)]
    demo_tutee, demo_tutor = ids["tutee"][0], ids["tutor"][0]

    def free(person, day, start, end):
        return all(end <= s or e <= start for s, e in busy.get((person, day), []))

    def book(tutee, tutor, day, start, duration, status, note=""):
        subject_code = rng.choice(tutor_subjects[tutor])
        # Tutees sometimes ask for the prerequisite of what the tutor lists.
        prereq = next((p for c, _t, p in SUBJECTS if c == subject_code), None)
        if prereq and rng.random() < 0.3:
            subject_code = prereq
        topic = rng.choice(TOPICS[subject_code])
        topic = topic[0].upper() + topic[1:]  # not .capitalize(): it would turn "JSON" into "json"
        request_id = conn.execute(
            """INSERT INTO requests (tutee_id, tutor_id, subject_id, topic, session_date, start_minute, duration_minutes,
                                     status, status_note, match_score, price, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (tutee, tutor, subject_ids[subject_code], topic, day.isoformat(), start, duration, status, note,
             rng.randint(60, 100), price_for(duration, DEFAULT_HOURLY_RATE),
             f"{day - timedelta(days=rng.randint(2, 6))} 09:00:00", f"{day} 18:00:00"),
        ).lastrowid
        for person in (tutee, tutor):
            busy.setdefault((person, day), []).append((start, start + duration))
        if status in ("logged", "confirmed", "disputed", "voided"):
            minutes = duration + rng.choice((-15, 0, 0, 0, 15))
            conn.execute(
                """INSERT INTO session_logs (request_id, tutor_id, tutee_id, subject_id, session_date, minutes, notes, source, counted, logged_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 'app', ?, ?)""",
                (request_id, tutor, tutee, subject_ids[subject_code], day.isoformat(), minutes,
                 rng.choice(("Went through practice problems.", "Reviewed the lecture notes together.", "Debugged the tutee's project.", "")),
                 1 if status == "confirmed" else 0, f"{day} 18:00:00"),
            )
        return request_id

    def slot_for(tutor, day):
        windows = [w for w in tutor_windows[tutor] if w[0] == day.weekday()]
        if not windows:
            return None
        _weekday, w_start, w_end = rng.choice(windows)
        duration = rng.choice((60, 60, 90, 120))
        if w_end - w_start < duration:
            duration = w_end - w_start
        return w_start, duration

    past_statuses = ("confirmed",) * 10 + ("logged", "disputed", "declined", "cancelled", "no_show")
    for offset in range(0, 77):
        day = start_day + timedelta(days=offset)
        if day == today() or day.weekday() == 6 or day.isoformat() in holiday_dates:
            continue
        upcoming = day > today()
        for tutor in rng.sample(ids["tutor"], k=rng.randint(1, 3)):
            slot = slot_for(tutor, day)
            if slot is None:
                continue
            start, duration = slot
            if not free(tutor, day, start, start + duration):
                continue
            tutees = [t for t in ids["tutee"] if free(t, day, start, start + duration)]
            if not tutees:
                continue
            # The demo accounts get a share of everything so each screen has something to show.
            tutee = demo_tutee if (tutor == demo_tutor or rng.random() < 0.12) and demo_tutee in tutees else rng.choice(tutees)
            if upcoming:
                status = rng.choice(("pending", "scheduled", "scheduled"))
            else:
                status = rng.choice(past_statuses)
            note = {"declined": "I have a quiz that day, sorry.", "cancelled": "Class schedule changed."}.get(status, "")
            book(tutee, tutor, day, start, duration, status, note)

    # Make sure the demo tutee always has something waiting for them to confirm
    # and an accepted session to pay for, and the demo tutor something to
    # accept, whatever the random draw gave.
    for status, days_ago in (("logged", 2), ("pending", -3), ("scheduled", -4)):
        day = today() - timedelta(days=days_ago)
        while day.weekday() == 6 or day.isoformat() in holiday_dates or day == today():
            day += timedelta(days=1 if days_ago < 0 else -1)
        for start in range(8 * 60, 17 * 60, 30):
            if free(demo_tutee, day, start, start + 60) and free(demo_tutor, day, start, start + 60):
                book(demo_tutee, demo_tutor, day, start, 60, status)
                break


def _seed_payments(conn):
    """Payments that match each session's story. Its own random generator,
    so adding payments didn't change any of the sessions drawn above."""
    rng = random.Random(150)
    rows = conn.execute("SELECT id, tutee_id, status, session_date, start_minute, price, created_at FROM requests ORDER BY id").fetchall()
    demo_tutee = conn.execute("SELECT id FROM users WHERE email = ?", (DEMO_ACCOUNTS[0][2],)).fetchone()[0]
    # The demo tutee's last accepted session stays unpaid, so the Pay button is there to show.
    to_pay = max((r["id"] for r in rows if r["tutee_id"] == demo_tutee and r["status"] == "scheduled"), default=None)
    for number, row in enumerate(rows, start=1):
        status = row["status"]
        if row["id"] == to_pay:
            continue
        if status in ("logged", "confirmed", "disputed", "voided", "no_show"):
            outcome = "paid"  # logging needs a paid session; a no-show tutee isn't refunded
        elif status == "scheduled":
            outcome = "paid" if rng.random() < 0.6 else None  # some still to pay
        elif status == "cancelled":
            outcome = rng.choice(("refund_due", "refunded", None))  # cancelled after or before paying
        else:
            outcome = None  # pending or declined: nothing to pay yet
        if outcome is None:
            continue
        # Paid a day or two before the session, like most tutees do, and
        # never later than yesterday, so no payment is stamped in the future.
        session_day = date.fromisoformat(row["session_date"])
        paid_day = min(session_day - timedelta(days=rng.randint(1, 2)), today() - timedelta(days=1))
        paid_at = f"{paid_day.isoformat()} {rng.randint(8, 21):02d}:{rng.randint(0, 59):02d}:00"
        conn.execute(
            """INSERT INTO payments (request_id, amount, status, provider, reference_no, channel, created_at, paid_at, updated_at)
               VALUES (?, ?, ?, 'simulated', ?, ?, ?, ?, ?)""",
            (row["id"], row["price"], outcome, f"PH-SEED-{number:04d}", rng.choice(("GCASH", "GCASH", "PAYMAYA", "QRPH")), paid_at, paid_at, paid_at),
        )


def _seed_earlier_terms(conn, rng, tutor_ids, tutor_subjects, subject_ids, tutee_ids):
    """Hours from earlier terms' paper logbooks, so the certificate list has tutors on it."""
    targets = [86, 52, 44, 31, 24, 21] + [rng.randint(3, 18) for _ in tutor_ids[6:]]
    for tutor, target_hours in zip(tutor_ids, targets):
        remaining = target_hours * 60
        day = today() - timedelta(days=400)
        while remaining > 0:
            minutes = min(remaining, rng.choice((60, 90, 120)))
            day += timedelta(days=rng.randint(1, 3))
            if day.weekday() == 6:
                day += timedelta(days=1)
            conn.execute(
                """INSERT INTO session_logs (tutor_id, tutee_id, subject_id, session_date, minutes, notes, source, counted, import_key)
                   VALUES (?, ?, ?, ?, ?, 'Earlier term (paper logbook)', 'paper', 1, ?)""",
                (tutor, rng.choice(tutee_ids), subject_ids[rng.choice(tutor_subjects[tutor])], day.isoformat(), minutes,
                 f"archive:{tutor}:{day}:{remaining}"),
            )
            remaining -= minutes


def main():
    conn = connect(Config.DATABASE_PATH)
    try:
        init_schema(conn)
        seed(conn, quiet=False)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
