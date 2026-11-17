from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from .models import Project, ProjectPage, ProjectVersion


def make_project(name='p'):
    user = get_user_model().objects.create_user(f'{name}@example.com', 'pw', name=name)
    team = apps.get_model('teams', 'Team').objects.create(name='team', created_by=user)
    return Project.objects.create(team=team, name=name, base_url='https://example.com', created_by=user)


class ProjectModelTests(TestCase):
    def test_version_no_is_unique_per_project(self):
        a, b = make_project('a'), make_project('b')
        ProjectVersion.objects.create(project=a, version_no=1, created_by=a.created_by)
        ProjectVersion.objects.create(project=b, version_no=1, created_by=b.created_by)  # other project: fine
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProjectVersion.objects.create(project=a, version_no=1, created_by=a.created_by)

    def test_page_url_is_unique_per_project(self):
        a, b = make_project('a'), make_project('b')
        ProjectPage.objects.create(project=a, url='https://example.com/x')
        ProjectPage.objects.create(project=b, url='https://example.com/x')
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProjectPage.objects.create(project=a, url='https://example.com/x')

    def test_deleting_project_cascades(self):
        p = make_project()
        ProjectVersion.objects.create(project=p, version_no=1, created_by=p.created_by)
        ProjectPage.objects.create(project=p, url='https://example.com/x')
        p.delete()
        self.assertEqual(ProjectVersion.objects.count() + ProjectPage.objects.count(), 0)

    def test_creator_cannot_be_hard_deleted(self):
        p = make_project()
        ProjectVersion.objects.create(project=p, version_no=1, created_by=p.created_by)
        with self.assertRaises(ProtectedError):
            p.created_by.delete()
