"""Everything C reads from A's apps (team_members, project guests, users) goes through this module, like
projects.common does for B: when A's real models land, only this file needs adjusting.

Uses the column names of docs/db/schema.sql: team_members(team_id, user_id, permission_role, work_role, joined_at).
"""
from django.apps import apps
from django.contrib.auth import get_user_model

ADMIN_ROLES = ('owner', 'admin')


def _team_member_model():
    return apps.get_model('teams', 'TeamMember')


def _project_guest_model():
    """project_members (outside guests). A owns it; it may not exist yet."""
    try:
        return apps.get_model('teams', 'ProjectMember')
    except LookupError:
        return None


def is_team_member(user_id, team_id) -> bool:
    return _team_member_model().objects.filter(team_id=team_id, user_id=user_id).exists()


def is_team_admin(user, team_id) -> bool:
    """owner / admin of the team (K4: only they reassign directly)."""
    return _team_member_model().objects.filter(team_id=team_id, user_id=user.pk, permission_role__in=ADMIN_ROLES).exists()


def members_with_role(team_id, work_role) -> list[tuple[int, object]]:
    """(user_id, joined_at) of the team members whose work_role matches -- the auto-assignment candidates."""
    rows = _team_member_model().objects.filter(team_id=team_id, work_role=work_role)
    return list(rows.values_list('user_id', 'joined_at'))


def people_of_project(project) -> dict[int, str]:
    """{user_id: name} of everyone who can open the project: its team's members and its guests (mention targets)."""
    ids = set(_team_member_model().objects.filter(team_id=project.team_id).values_list('user_id', flat=True))
    guests = _project_guest_model()
    if guests is not None:
        ids |= set(guests.objects.filter(project_id=project.pk).values_list('user_id', flat=True))
    return names_of(ids)


def names_of(user_ids) -> dict[int, str]:
    return dict(get_user_model().objects.filter(pk__in=user_ids).values_list('pk', 'name'))
