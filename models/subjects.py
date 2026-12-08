"""Subjects and their prerequisite chains.

A tutor who is qualified for a subject can also tutor what comes before
it: someone who tutors Data Structures has passed Programming 2 and
Programming 1. Chains have no fixed length (some are 1 step, some 4), so
the walk is recursive: the code has the same shape as the data.
"""


def prerequisite_chain(subject_id, prerequisite_of, _visited=None):
    """All subjects that come before `subject_id`, nearest first.

    prerequisite_of maps subject id -> its prerequisite's id (or None).
    Example: {3: 2, 2: 1, 1: None} and subject 3 -> [2, 1].

    Base cases (where the recursion stops):
    - the subject has no prerequisite, or
    - we reached a subject already visited. A coordinator could mistakenly
      make A need B and B need A; without this check that loop would
      recurse until Python's recursion limit. The visited set makes it stop.
    """
    if _visited is None:
        _visited = {subject_id}
    parent = prerequisite_of.get(subject_id)
    if parent is None or parent in _visited:
        return []
    _visited.add(parent)
    return [parent] + prerequisite_chain(parent, prerequisite_of, _visited)


def covered_subjects(qualified_ids, prerequisite_of):
    """What a tutor can teach: {subject_id: steps_down_the_chain}.

    Their own subjects are 0 steps; each prerequisite below is one more.
    When two paths reach the same subject, the shorter one is kept.
    """
    covered = {}
    for subject_id in qualified_ids:
        covered[subject_id] = 0
    for subject_id in qualified_ids:
        for depth, earlier in enumerate(prerequisite_chain(subject_id, prerequisite_of), start=1):
            if earlier not in covered or depth < covered[earlier]:
                covered[earlier] = depth
    return covered


def would_create_cycle(subject_id, new_prerequisite_id, prerequisite_of):
    """True if making new_prerequisite_id the prerequisite of subject_id makes a loop."""
    if new_prerequisite_id is None:
        return False
    if new_prerequisite_id == subject_id:
        return True
    return subject_id in prerequisite_chain(new_prerequisite_id, prerequisite_of)
