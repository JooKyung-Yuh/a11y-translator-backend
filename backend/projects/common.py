"""Access checks and errors shared by B's views. A's apps are touched only here (and in testing.py)."""
from django.apps import apps
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import APIException, PermissionDenied
from teams.permissions import can_access_project  # provided by A (A-04); signature from README

from .models import Project
from .urlnorm import InvalidUrl, normalize_url

URL_MAX = 700  # projects.base_url / project_pages.url / scans.target_url are VARCHAR(700)


def clean_url(value: str) -> str:
    """Same rules as the frontend (see urlnorm); the stored value is the normalized one."""
    try:
        url = normalize_url(value)
    except InvalidUrl as e:
        raise serializers.ValidationError(str(e)) from None
    if len(url) > URL_MAX:
        raise serializers.ValidationError('주소가 너무 길어요.')
    return url


class Conflict(APIException):
    status_code = 409
    default_detail = '이미 있는 항목이에요.'
    default_code = 'conflict'


def is_team_member(user, team_id) -> bool:
    """Is `user` in `team_id`? Not part of A's agreed helpers, so the lookup lives in this one function:
    adjust it here if A's membership model is named differently (schema table: team_members)."""
    team_member = apps.get_model('teams', 'TeamMember')
    return team_member.objects.filter(team_id=team_id, user_id=user.pk).exists()


def ensure_team_member(user, team_id) -> None:
    """403 for non-members (README: "팀원 아니면 403"), also when the team does not exist."""
    if not is_team_member(user, team_id):
        raise PermissionDenied()


def get_project_for(user, project_id) -> Project:
    """404 when the project does not exist, 403 when `can_access_project` says no."""
    project = get_object_or_404(Project, pk=project_id)
    if not can_access_project(user, project):
        raise PermissionDenied()
    return project
