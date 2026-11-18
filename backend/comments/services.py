import re

from teams.models import TeamMember

# @email or @name (letters incl. Korean, digits, . _ -)
MENTION_RE = re.compile(r'@([\w.+\-]+@[\w\-]+\.[\w.\-]+|[\w가-힣.\-]+)')


def find_mentions(body, team_id):
    """Map @tokens to team members by email, email local part, or name (case-insensitive)."""
    tokens = {t.lower() for t in MENTION_RE.findall(body or '')}
    if not tokens:
        return []
    users = []
    for m in TeamMember.objects.filter(team_id=team_id).select_related('user'):
        u = m.user
        keys = {u.email.lower(), u.email.split('@')[0].lower(), (u.name or '').lower().replace(' ', '')}
        if keys & tokens:
            users.append(u)
    return users
