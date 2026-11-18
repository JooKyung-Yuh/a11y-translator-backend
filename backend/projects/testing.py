"""Test factories shared by B's tests.

Everything that depends on A's models (User, Team, TeamMember) lives here, so when A's real apps land
this is the only test file to adapt.
"""
import itertools

from django.apps import apps
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from .models import Project, ProjectPage, ProjectVersion

_seq = itertools.count(1)


def api_client(user=None):
    client = APIClient()
    if user:
        client.force_authenticate(user)
    return client


def make_user(name='u', **extra):
    return get_user_model().objects.create_user(f'{name}{next(_seq)}@example.com', 'pw', name=name, **extra)


def add_member(team, user):
    return apps.get_model('teams', 'TeamMember').objects.create(team=team, user=user)


def make_team(owner=None):
    """A team whose creator is also a member."""
    owner = owner or make_user('owner')
    team = apps.get_model('teams', 'Team').objects.create(name='team', created_by=owner)
    add_member(team, owner)
    return team


def make_project(team=None, **kw):
    team = team or make_team()
    kw.setdefault('name', 'project')
    kw.setdefault('base_url', 'https://example.com')
    return Project.objects.create(team=team, created_by=team.created_by, **kw)


def make_version(project, version_no=None):
    if version_no is None:
        version_no = project.versions.count() + 1
    return ProjectVersion.objects.create(project=project, version_no=version_no, created_by=project.created_by)


def make_page(project, url='https://example.com/page'):
    return ProjectPage.objects.create(project=project, url=url)
