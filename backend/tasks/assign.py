"""Auto-assignment rule (C-03), kept free of the database so it can be tested on its own.

README (K2): among team members whose work_role matches role_rules[issue.category], pick the one with the
fewest open tasks (todo + in_progress); ties go to the earliest joined_at (then the smaller user id).
"""
OPEN_STATUSES = ('todo', 'in_progress')


def choose_assignee(candidates, open_counts):
    """candidates: [(user_id, joined_at)], open_counts: {user_id: n}. Returns a user_id, or None when nobody fits."""
    if not candidates:
        return None
    user_id, _ = min(candidates, key=lambda c: (open_counts.get(c[0], 0), c[1], c[0]))
    return user_id


PRIORITY_BY_SEVERITY = {'critical': 'high', 'serious': 'high', 'moderate': 'normal', 'minor': 'low'}


def priority_for(severity: str) -> str:
    """Initial task priority from the issue's severity (schema: "이슈 severity에서 초기값")."""
    return PRIORITY_BY_SEVERITY.get(severity, 'normal')
