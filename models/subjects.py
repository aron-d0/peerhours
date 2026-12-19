"""Subjects and their prerequisite chains (walked recursively)."""


def prerequisite_chain(subject_id, prerequisite_of, _visited=None):
    """All prerequisites of a subject, nearest first. Stops at a loop."""
    if _visited is None:
        _visited = {subject_id}
    parent = prerequisite_of.get(subject_id)
    if parent is None or parent in _visited:
        return []
    _visited.add(parent)
    return [parent] + prerequisite_chain(parent, prerequisite_of, _visited)


def covered_subjects(qualified_ids, prerequisite_of):
    """Subjects a tutor can teach, with how many steps down the chain."""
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
