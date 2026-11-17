import itertools

from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from projects.models import Project, ProjectPage, ProjectVersion

from .models import Issue, IssueElement, IssueSuggestion, Scan


_seq = itertools.count(1)


def make_user(name='u'):
    return get_user_model().objects.create_user(f'{name}{next(_seq)}@example.com', 'pw', name=name)


def make_scan(user=None, **kw):
    user = user or make_user()
    kw.setdefault('target_url', 'https://example.com')
    return Scan.objects.create(scanned_by=user, wcag_standard='wcag_2_1_aa', viewport_width=1440, **kw)


def make_issue(scan, no=1, **kw):
    kw.setdefault('rule_id', 'image-alt')
    kw.setdefault('category', 'alt_text')
    kw.setdefault('severity', 'serious')
    return Issue.objects.create(scan=scan, issue_no=no, title='t', description='d', **kw)


class ScanModelTests(TestCase):
    def test_defaults_and_unfiled(self):
        s = make_scan()
        self.assertEqual(s.status, 'queued')
        self.assertIsNone(s.version_id)
        self.assertIsNone(s.page_id)
        self.assertIsNotNone(s.scanned_at)

    def test_status_check_constraint(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_scan(status='bogus')

    def test_severity_check_constraint(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_issue(make_scan(), severity='huge')

    def test_issue_no_unique_per_scan(self):
        a, b = make_scan(), make_scan()
        make_issue(a, 1)
        make_issue(b, 1)  # other scan: fine
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_issue(a, 1)

    def test_one_suggestion_per_role(self):
        issue = make_issue(make_scan())
        IssueSuggestion.objects.create(issue=issue, role='designer', content='c')
        IssueSuggestion.objects.create(issue=issue, role='developer', content='c', extra_data={'colors': ['#767676']})
        with self.assertRaises(IntegrityError), transaction.atomic():
            IssueSuggestion.objects.create(issue=issue, role='designer', content='again')

    def test_deleting_scan_cascades_to_issue_children(self):
        scan = make_scan()
        issue = make_issue(scan)
        IssueElement.objects.create(issue=issue, pin_no=1, css_selector='img.hero')
        IssueSuggestion.objects.create(issue=issue, role='developer', content='c')
        scan.delete()
        self.assertEqual(Issue.objects.count() + IssueElement.objects.count() + IssueSuggestion.objects.count(), 0)

    def test_deleting_project_cascades_to_scans(self):
        user = make_user()
        team = apps.get_model('teams', 'Team').objects.create(name='t', created_by=user)
        project = Project.objects.create(team=team, name='p', base_url='https://example.com', created_by=user)
        version = ProjectVersion.objects.create(project=project, version_no=1, created_by=user)
        page = ProjectPage.objects.create(project=project, url='https://example.com')
        make_scan(user, version=version, page=page)
        project.delete()
        self.assertEqual(Scan.objects.count(), 0)

    def test_scanner_cannot_be_hard_deleted(self):
        s = make_scan()
        with self.assertRaises(ProtectedError):
            s.scanned_by.delete()
