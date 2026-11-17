from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase

from .models import Issue, IssueElement, IssueSuggestion, Scan
from .testdata.build_sample_fixture import FIXTURE, build, render


class SampleFixtureTests(TestCase):
    def test_checked_in_fixture_matches_the_parser(self):
        self.assertEqual(
            FIXTURE.read_text(encoding='utf-8'),
            render(build()),
            'sample_scan.json is out of date. Regenerate: cd backend && python -m scans.testdata.build_sample_fixture',
        )

    def test_loaddata_creates_one_scan_with_its_issues(self):
        get_user_model().objects.create(pk=1, email='sample@example.com', name='sample')  # fixture expects user pk=1
        call_command('loaddata', 'sample_scan', verbosity=0)
        scan = Scan.objects.get()
        self.assertEqual((scan.status, scan.version_id, scan.page_id, scan.scanned_by_id), ('done', None, None, 1))
        self.assertEqual(Issue.objects.filter(scan=scan).count(), 7)
        self.assertEqual(IssueElement.objects.count(), 12)
        self.assertEqual(IssueSuggestion.objects.count(), 4)
        self.assertEqual(IssueElement.objects.filter(bbox_x__isnull=True).count(), 3)

    def test_loaddata_twice_is_harmless(self):
        get_user_model().objects.create(pk=1, email='sample@example.com', name='sample')
        call_command('loaddata', 'sample_scan', verbosity=0)
        call_command('loaddata', 'sample_scan', verbosity=0)
        self.assertEqual((Scan.objects.count(), Issue.objects.count()), (1, 7))
