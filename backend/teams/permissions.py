from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission

from .models import TeamMember


def team_role(user, team):
    """Return the TeamMember row of `user` in `team`, or None."""
    return TeamMember.objects.filter(team=team, user=user).first()


def can_access_project(user, project):
    """Team member of the project's team, or invited guest of this project."""
    if not user.is_authenticated or project is None:
        return False
    if TeamMember.objects.filter(team_id=project.team_id, user=user).exists():
        return True
    return project.guests.filter(user=user).exists()


def require_project(user, project):
    if not can_access_project(user, project):
        raise PermissionDenied('not a member of this project')
    return project


def require_team_member(user, team, roles=None):
    m = team_role(user, team)
    if m is None or (roles and m.permission_role not in roles):
        raise PermissionDenied('not allowed in this team')
    return m


def get_project_or_403(user, project_id):
    from projects.models import Project
    return require_project(user, get_object_or_404(Project, pk=project_id))


class IsProjectMember(BasePermission):
    """Object permission for any model that can reach a project via `.project`."""

    def has_object_permission(self, request, view, obj):
        return can_access_project(request.user, getattr(obj, 'project', obj))
