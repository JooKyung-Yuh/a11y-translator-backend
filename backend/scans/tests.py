from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from projects.testing import make_page, make_project, make_user, make_version

from .models import Issue, IssueElement, IssueSuggestion, Scan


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
        project = make_project()
        make_scan(project.created_by, version=make_version(project), page=make_page(project))
        project.delete()
        self.assertEqual(Scan.objects.count(), 0)

    def test_scanner_cannot_be_hard_deleted(self):
        s = make_scan()
        with self.assertRaises(ProtectedError):
            s.scanned_by.delete()
