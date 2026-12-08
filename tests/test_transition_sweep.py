"""Every status change, by every role, through the real HTTP route.

For each (current status, wanted status, role) the request is set up in
the current status and the role tries the change. It must succeed
exactly when both STATUS_TRANSITIONS and ROLE_TRANSITIONS allow it:
409 when the workflow forbids it, 403 when the role may not.
"""

from tests.helpers import AppTestCase, last_open_day

from models.request import ROLE_TRANSITIONS, STATUS_TRANSITIONS, STATUSES

ROLE_LOGIN = {"tutee": "tutee", "tutor": "tutor", "coordinator": "coordinator"}


class TransitionSweepTests(AppTestCase):
    def test_every_transition_for_every_role(self):
        checked = 0
        for role in ROLE_LOGIN:
            self.login_as(ROLE_LOGIN[role])
            for current in STATUSES:
                for wanted in STATUSES:
                    if wanted == "logged" or wanted == current:
                        continue  # logging has its own route (tested elsewhere)
                    # Past session for changes that need it, future for accepting.
                    day = None if (current, wanted) == ("pending", "scheduled") else last_open_day()
                    self.conn.execute("DELETE FROM session_logs")
                    self.conn.execute("DELETE FROM requests")
                    request_id = self.insert_request(current, day=day)
                    response = self.client.put(
                        f"/api/requests/{request_id}/status", json={"status": wanted, "note": "Sweep test reason"}
                    )
                    allowed = wanted in STATUS_TRANSITIONS[current] and (current, wanted) in ROLE_TRANSITIONS[role]
                    with self.subTest(role=role, current=current, wanted=wanted):
                        if allowed:
                            self.assertEqual(response.status_code, 200, response.get_json())
                            self.assertEqual(self.status_of(request_id), wanted)
                        else:
                            expected = 409 if wanted not in STATUS_TRANSITIONS[current] else 403
                            self.assertEqual(response.status_code, expected, (response.get_json(), role, current, wanted))
                            self.assertEqual(self.status_of(request_id), current)  # unchanged
                    checked += 1
        # 3 roles x (8 statuses x 7 targets + "logged" x 8 targets): every pair was tried.
        self.assertEqual(checked, 3 * (8 * 7 + 8))
