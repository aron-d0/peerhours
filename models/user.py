"""People who use PeerHours: tutees, tutors and coordinators.

User is the parent class. Each role is a child class that inherits the
shared parts (name, e-mail, password check) and overrides what differs
(its home page, what it may do, how it describes itself). Code that holds
"a user" can call user.home_path() without knowing which role it is:
that is polymorphism.
"""

from werkzeug.security import check_password_hash, generate_password_hash


class User:
    role = "user"
    # What each role may do. Child classes replace this set.
    permissions = frozenset()

    def __init__(self, user_id, full_name, email, password_hash, *, program="", year_level=None, bio="", is_active=True):
        self.id = user_id
        self.full_name = full_name
        self.email = email
        self.program = program
        self.year_level = year_level
        self.bio = bio
        self.is_active = bool(is_active)
        # _protected: meant for this class and its children, not outside code.
        self._first_name = full_name.split(" ")[0] if full_name else ""
        # __private: Python renames this to _User__password_hash, so even a
        # child class can't read it by accident. The hash only leaves this
        # object through check_password(), never through to_dict().
        self.__password_hash = password_hash

    @staticmethod
    def hash_password(plain):
        # werkzeug's default is scrypt with a random salt per password.
        return generate_password_hash(plain)

    def check_password(self, plain):
        return check_password_hash(self.__password_hash, plain)

    def can(self, permission):
        return permission in self.permissions

    def home_path(self):
        return "/"

    def describe(self):
        return f"{self.full_name} ({self.role})"

    def to_dict(self):
        return {
            "id": self.id,
            "role": self.role,
            "full_name": self.full_name,
            "first_name": self._first_name,
            "email": self.email,
            "program": self.program,
            "year_level": self.year_level,
            "bio": self.bio,
            "is_active": self.is_active,
        }

    @classmethod
    def from_row(cls, row):
        """Build the right child class from a database row, chosen by its role."""
        user_class = ROLE_CLASSES.get(row["role"], User)
        return user_class(
            row["id"],
            row["full_name"],
            row["email"],
            row["password_hash"],
            program=row["program"],
            year_level=row["year_level"],
            bio=row["bio"],
            is_active=row["is_active"],
        )


class Tutee(User):
    role = "tutee"
    permissions = frozenset({"request.create", "request.edit_own", "request.confirm_hours"})

    def home_path(self):
        return "/tutee"

    def describe(self):
        year = f", year {self.year_level}" if self.year_level else ""
        return f"{self.full_name}, tutee ({self.program}{year})"


class Tutor(User):
    role = "tutor"
    permissions = frozenset({"request.respond", "hours.log", "profile.edit_subjects"})

    def home_path(self):
        return "/tutor"

    def describe(self):
        return f"{self.full_name}, peer tutor ({self.program})"


class Coordinator(User):
    role = "coordinator"
    permissions = frozenset({"hours.view_all", "hours.resolve", "subjects.manage", "users.manage", "pipeline.run"})

    def home_path(self):
        return "/coordinator"

    def describe(self):
        return f"{self.full_name}, student services coordinator"


ROLE_CLASSES = {"tutee": Tutee, "tutor": Tutor, "coordinator": Coordinator}
# Only these two may sign themselves up; coordinators are created by a coordinator.
SELF_SIGNUP_ROLES = ("tutee", "tutor")
