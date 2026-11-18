"""A-04 / A-10: the access rule every app shares.

A user can open a project if they are in team_members for its team OR in project_members for that project.
"""
from rest_framework.permissions import BasePermission

from .models import ProjectMember, TeamMember

ADMIN_ROLES = ('owner', 'admin')


def can_access_project(user, project) -> bool:
    if not getattr(user, 'is_authenticated', False) or project is None:
        return False
    if TeamMember.objects.filter(team_id=project.team_id, user_id=user.pk).exists():
        return True
    return ProjectMember.objects.filter(project_id=project.pk, user_id=user.pk).exists()


def is_team_admin(user, team_id) -> bool:
    return TeamMember.objects.filter(team_id=team_id, user_id=user.pk, permission_role__in=ADMIN_ROLES).exists()


class IsProjectMember(BasePermission):
    """For object views whose object is a Project or has `.project`."""

    def has_object_permission(self, request, view, obj):
        project = obj if obj.__class__.__name__ == 'Project' else getattr(obj, 'project', None)
        return can_access_project(request.user, project)
