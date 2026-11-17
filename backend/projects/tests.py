from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from .models import ProjectPage, ProjectVersion
from .testing import make_project


class ProjectModelTests(TestCase):
    def test_version_no_is_unique_per_project(self):
        a, b = make_project(), make_project()
        ProjectVersion.objects.create(project=a, version_no=1, created_by=a.created_by)
        ProjectVersion.objects.create(project=b, version_no=1, created_by=b.created_by)  # other project: fine
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProjectVersion.objects.create(project=a, version_no=1, created_by=a.created_by)

    def test_page_url_is_unique_per_project(self):
        a, b = make_project(), make_project()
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
