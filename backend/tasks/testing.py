"""Test helpers shared by C's tests (tasks, comments). Builds on B's factories (projects.testing, scans.tests).

Like B's projects.testing, the only place C's tests touch A's models (TeamMember) is here.
"""
from datetime import timedelta

from django.apps import apps
from django.utils import timezone

from projects.testing import api_client, make_page, make_project, make_team, make_user, make_version  # noqa: F401
from scans.tests import make_issue, make_scan  # noqa: F401

from .models import Task


def join(team, user, work_role=None, permission_role='member', days_ago=None):
    """Add `user` to `team` with a work role. days_ago sets joined_at (earlier = more days ago)."""
    member_model = apps.get_model('teams', 'TeamMember')
    member, _ = member_model.objects.update_or_create(
        team=team, user=user, defaults={'work_role': work_role, 'permission_role': permission_role},
    )
    if days_ago is not None:
        member_model.objects.filter(pk=member.pk).update(joined_at=timezone.now() - timedelta(days=days_ago))
    return member


def make_owned_project():
    """A project whose team creator is an `owner` member. Returns (project, owner)."""
    project = make_project()
    owner = project.created_by
    join(project.team, owner, permission_role='owner')
    return project, owner


def filed_scan(project, status='done', page_url='https://example.com/page', version=None):
    """A scan filed into `project` (version + page set)."""
    version = version or make_version(project)
    page = project.pages.filter(url=page_url).first() or make_page(project, url=page_url)
    return make_scan(project.created_by, version=version, page=page, status=status, target_url=page_url)


def make_task(project, **kw):
    kw.setdefault('title', 'task')
    return Task.objects.create(project=project, **kw)
