from types import SimpleNamespace
from unittest import mock

from django.apps import apps
from django.core.exceptions import FieldError
from django.core.management import call_command
from django.test import TestCase

from projects.testing import add_member, api_client, make_page, make_project, make_user, make_version

from .models import Issue, Scan
from .tests import make_issue, make_scan

SCAN_FIELDS = ['error_message', 'filed_at', 'page_height', 'page_id', 'scan_id', 'scanned_at', 'scanned_by', 'screenshot_url',
               'status', 'target_url', 'version_id', 'viewport_width', 'wcag_standard']


class SampleDataMixin:
    """The unfiled sample scan (B-03 fixture) owned by the user with pk=1."""

    def load_sample(self):
        self.owner = make_user('owner', pk=1)
        call_command('loaddata', 'sample_scan', verbosity=0)
        self.scan = Scan.objects.get()
        self.client_ = api_client(self.owner)


class ScanDetailTests(SampleDataMixin, TestCase):
    """S2  GET /api/scans/<scan_id>/"""

    def setUp(self):
        self.load_sample()
        self.url = f'/api/scans/{self.scan.pk}/'

    def test_status_and_summary_of_the_sample_scan(self):
        res = self.client_.get(self.url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(sorted(res.data), sorted([*SCAN_FIELDS, 'summary']))
        self.assertEqual((res.data['status'], res.data['target_url'], res.data['version_id'], res.data['page_id']),
                         ('done', 'https://example.com/shop', None, None))
        self.assertEqual(res.data['summary'], {
            'issue_count': 7,
            'by_severity': {'critical': 2, 'serious': 4, 'moderate': 1, 'minor': 0},
            'by_category': {'color_contrast': 1, 'alt_text': 1, 'keyboard': 1, 'form_label': 1, 'other': 3},
        })

    def test_queued_scan_has_an_empty_summary(self):
        scan = make_scan(self.owner)
        summary = self.client_.get(f'/api/scans/{scan.pk}/').data['summary']
        self.assertEqual(summary['issue_count'], 0)
        self.assertEqual(set(summary['by_severity'].values()) | set(summary['by_category'].values()), {0})

    def test_failed_scan_shows_the_reason(self):
        scan = make_scan(self.owner, status='failed', error_message='사이트에 연결하지 못했어요.')
        data = self.client_.get(f'/api/scans/{scan.pk}/').data
        self.assertEqual((data['status'], data['error_message']), ('failed', '사이트에 연결하지 못했어요.'))

    def test_unfiled_scan_is_only_for_its_owner(self):
        team_mate = make_user('mate')
        self.assertEqual(api_client(team_mate).get(self.url).status_code, 403)
        self.assertIn(api_client().get(self.url).status_code, (401, 403))

    def test_filed_scan_follows_the_project(self):
        project = make_project()
        member = make_user('member')
        add_member(project.team, member)
        scan = make_scan(project.created_by, version=make_version(project), page=make_page(project))
        url = f'/api/scans/{scan.pk}/'
        self.assertEqual(api_client(member).get(url).status_code, 200)  # a teammate, not the one who ran it
        self.assertEqual(api_client(project.created_by).get(url).status_code, 200)
        self.assertEqual(api_client(make_user('stranger')).get(url).status_code, 403)

    def test_filing_takes_the_scan_away_from_a_non_member_owner(self):
        project = make_project()
        scan = make_scan(self.owner, version=make_version(project), page=make_page(project))  # owner is not in that team
        self.assertEqual(api_client(self.owner).get(f'/api/scans/{scan.pk}/').status_code, 403)

    def test_missing_scan_is_404(self):
        self.assertEqual(self.client_.get('/api/scans/999999/').status_code, 404)


class IssueListTests(SampleDataMixin, TestCase):
    """S3  GET /api/scans/<scan_id>/issues/"""

    def setUp(self):
        self.load_sample()
        self.url = f'/api/scans/{self.scan.pk}/issues/'

    def rules(self, query=''):
        res = self.client_.get(self.url + query)
        self.assertEqual(res.status_code, 200)
        return [i['rule_id'] for i in res.data]

    def test_all_issues_in_issue_no_order_as_a_plain_list(self):
        res = self.client_.get(self.url)
        self.assertIsInstance(res.data, list)
        self.assertEqual([i['issue_no'] for i in res.data], list(range(1, 8)))
        self.assertEqual(sorted(res.data[0]), sorted(['issue_id', 'scan_id', 'issue_no', 'rule_id', 'category', 'wcag_criterion', 'severity',
                                                      'title', 'description', 'fingerprint', 'created_at', 'element_count']))

    def test_two_queries_however_many_issues(self):
        with self.assertNumQueries(2):  # scan, issues (with element counts)
            self.client_.get(self.url)

    def test_element_count(self):
        counts = {i['rule_id']: i['element_count'] for i in self.client_.get(self.url).data}
        self.assertEqual(counts, {'image-alt': 2, 'label': 1, 'color-contrast': 3, 'html-has-lang': 1, 'link-name': 1, 'target-size': 2, 'region': 2})

    def test_filters(self):
        self.assertEqual(self.rules('?severity=critical'), ['image-alt', 'label'])
        self.assertEqual(self.rules('?category=other'), ['html-has-lang', 'link-name', 'region'])
        self.assertEqual(self.rules('?rule_id=label'), ['label'])
        self.assertEqual(self.rules('?severity=serious&category=other'), ['html-has-lang', 'link-name'])  # filters combine (AND)
        self.assertEqual(self.rules('?severity=critical&category=keyboard'), [])

    def test_unknown_or_empty_filter_values(self):
        self.assertEqual(self.rules('?severity=huge'), [])
        self.assertEqual(len(self.rules('?severity=')), 7)  # an empty filter is ignored
        self.assertEqual(len(self.rules('?unknown=1')), 7)

    def test_filters_do_not_leak_other_scans(self):
        other = make_scan(self.owner)
        make_issue(other, 1, rule_id='image-alt', severity='critical')
        self.assertEqual(self.rules('?rule_id=image-alt'), ['image-alt'])

    def test_permissions(self):
        self.assertEqual(api_client(make_user('stranger')).get(self.url).status_code, 403)
        self.assertEqual(self.client_.get('/api/scans/999999/issues/').status_code, 404)


class IssueDetailTests(SampleDataMixin, TestCase):
    """S4  GET /api/scans/<scan_id>/issues/<issue_id>/"""

    def setUp(self):
        self.load_sample()

    def issue(self, rule_id):
        return Issue.objects.get(scan=self.scan, rule_id=rule_id)

    def get(self, issue, scan=None, client=None):
        scan = scan or self.scan
        return (client or self.client_).get(f'/api/scans/{scan.pk}/issues/{issue.pk}/')

    def test_issue_with_elements_and_suggestions(self):
        res = self.get(self.issue('color-contrast'))
        self.assertEqual(res.status_code, 200)
        d = res.data
        self.assertEqual((d['rule_id'], d['category'], d['severity'], d['wcag_criterion'], d['element_count']), ('color-contrast', 'color_contrast', 'serious', '1.4.3', 3))
        self.assertEqual([e['pin_no'] for e in d['elements']], [4, 5, 6])
        self.assertEqual(d['elements'][1]['css_selector'], 'button.cta-secondary')
        self.assertEqual([d['elements'][1][k] for k in ('bbox_x', 'bbox_y', 'bbox_width', 'bbox_height')], [161, 224, 102, 33])
        self.assertEqual(sorted(d['elements'][0]), sorted(['element_id', 'pin_no', 'css_selector', 'html_snippet', 'bbox_x', 'bbox_y', 'bbox_width', 'bbox_height']))
        self.assertEqual([s['role'] for s in d['suggestions']], ['designer', 'developer'])
        self.assertEqual(d['suggestions'][0]['extra_data']['fix_options'][0]['color'], '#767676')
        self.assertEqual(d['suggestions'][1]['code_snippet'], '.cta-secondary { color: #616161; }')
        self.assertEqual(sorted(d['suggestions'][0]), sorted(['suggestion_id', 'role', 'content', 'code_snippet', 'extra_data', 'created_at']))

    def test_element_outside_the_capture_has_null_bbox(self):
        d = self.get(self.issue('link-name')).data
        self.assertEqual([d['elements'][0][k] for k in ('bbox_x', 'bbox_y', 'bbox_width', 'bbox_height')], [None] * 4)

    def test_issue_without_suggestions(self):
        self.assertEqual(self.get(self.issue('label')).data['suggestions'], [])

    def test_no_linked_task_before_c_exists(self):
        self.assertIsNone(self.get(self.issue('label')).data['task'])

    def test_issue_of_another_scan_is_404(self):
        other = make_scan(self.owner)
        other_issue = make_issue(other, 1)
        self.assertEqual(self.get(other_issue, scan=self.scan).status_code, 404)
        self.assertEqual(self.get(other_issue, scan=other).status_code, 200)

    def test_permissions(self):
        self.assertEqual(self.get(self.issue('label'), client=api_client(make_user('stranger'))).status_code, 403)
        self.assertEqual(self.client_.get(f'/api/scans/{self.scan.pk}/issues/999999/').status_code, 404)

    def test_query_count_does_not_grow_with_the_data(self):
        issue = self.issue('color-contrast')
        with self.assertNumQueries(4):  # scan, issue, elements, suggestions
            self.get(issue)


class LinkedTaskTests(TestCase):
    """S4 `task`: C's tasks.Task, matched by project + fingerprint (C is not merged yet, so a fake model stands in)."""

    def setUp(self):
        self.project = make_project()
        self.user = self.project.created_by
        self.scan = make_scan(self.user, version=make_version(self.project), page=make_page(self.project))
        self.issue = make_issue(self.scan, 1, fingerprint='f' * 64)
        self.url = f'/api/scans/{self.scan.pk}/issues/{self.issue.pk}/'

    def fake_tasks(self, filter_impl):
        filter_calls = []
        fake_model = SimpleNamespace(objects=SimpleNamespace(filter=lambda **kw: (filter_calls.append(kw), filter_impl())[1]))
        real = apps.get_model
        patcher = mock.patch.object(apps, 'get_model', side_effect=lambda app, name=None, **kw: fake_model if app == 'tasks' else real(app, name, **kw))
        patcher.start()
        self.addCleanup(patcher.stop)
        return filter_calls

    def test_task_is_found_by_project_and_fingerprint(self):
        task = SimpleNamespace(pk=42, status='in_progress', priority='high', assignee_id=7)
        calls = self.fake_tasks(lambda: SimpleNamespace(first=lambda: task))
        res = api_client(self.user).get(self.url)
        self.assertEqual(res.data['task'], {'task_id': 42, 'status': 'in_progress', 'priority': 'high', 'assignee_id': 7})
        self.assertEqual(calls, [{'project_id': self.project.pk, 'issue_fingerprint': 'f' * 64}])

    def test_no_matching_task(self):
        self.fake_tasks(lambda: SimpleNamespace(first=lambda: None))
        self.assertIsNone(api_client(self.user).get(self.url).data['task'])

    def test_unfiled_scan_never_asks_for_tasks(self):
        unfiled = make_scan(self.user)
        issue = make_issue(unfiled, 1, fingerprint='a' * 64)
        calls = self.fake_tasks(lambda: SimpleNamespace(first=lambda: SimpleNamespace(pk=1)))
        self.assertIsNone(api_client(self.user).get(f'/api/scans/{unfiled.pk}/issues/{issue.pk}/').data['task'])
        self.assertEqual(calls, [])

    def test_issue_without_fingerprint_never_asks_for_tasks(self):
        issue = make_issue(self.scan, 2, fingerprint=None)
        calls = self.fake_tasks(lambda: SimpleNamespace(first=lambda: SimpleNamespace(pk=1)))
        self.assertIsNone(api_client(self.user).get(f'/api/scans/{self.scan.pk}/issues/{issue.pk}/').data['task'])
        self.assertEqual(calls, [])

    def test_task_model_with_other_field_names_does_not_break_the_page(self):
        def boom():
            raise FieldError('Cannot resolve keyword')

        self.fake_tasks(boom)
        with self.assertLogs('scans.services', level='WARNING'):
            res = api_client(self.user).get(self.url)
        self.assertEqual(res.status_code, 200)
        self.assertIsNone(res.data['task'])
