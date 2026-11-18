from django.test import TestCase

from projects.testing import add_member, api_client, make_page, make_project, make_user, make_version

from .models import Scan
from .services import file_scan
from .tests import make_issue, make_scan

SCAN_FIELDS = sorted(['error_message', 'filed_at', 'page_height', 'page_id', 'scan_id', 'scanned_at', 'scanned_by', 'screenshot_url',
                      'status', 'target_url', 'version_id', 'viewport_width', 'wcag_standard'])


class UnfiledInboxTests(TestCase):
    """S6  GET /api/scans/?unfiled=true"""

    def setUp(self):
        self.user = make_user('me')
        self.url = '/api/scans/?unfiled=true'

    def test_my_unfiled_scans_newest_first(self):
        first, second = make_scan(self.user), make_scan(self.user, status='done')
        failed = make_scan(self.user, status='failed', error_message='x')
        res = api_client(self.user).get(self.url)
        self.assertEqual(res.status_code, 200)
        self.assertIsInstance(res.data, list)
        self.assertEqual([s['scan_id'] for s in res.data], [failed.pk, second.pk, first.pk])
        self.assertEqual([s['status'] for s in res.data], ['failed', 'done', 'queued'])  # every status shows up in the inbox
        self.assertEqual(sorted(res.data[0]), SCAN_FIELDS)

    def test_other_peoples_and_filed_scans_are_not_listed(self):
        mine = make_scan(self.user)
        make_scan(make_user('someone else'))
        project = make_project()
        add_member(project.team, self.user)
        make_scan(self.user, version=make_version(project), page=make_page(project))  # already filed
        self.assertEqual([s['scan_id'] for s in api_client(self.user).get(self.url).data], [mine.pk])

    def test_empty_inbox(self):
        self.assertEqual(api_client(self.user).get(self.url).data, [])

    def test_only_unfiled_true_is_supported(self):
        for query in ['', '?unfiled=false', '?unfiled=1', '?unfiled=', '?unfiled=TRUE', '?other=true']:
            with self.subTest(query=query):
                res = api_client(self.user).get('/api/scans/' + query)
                self.assertEqual(res.status_code, 400)
                self.assertIn('unfiled', res.data)

    def test_anonymous_is_rejected(self):
        self.assertIn(api_client().get(self.url).status_code, (401, 403))


class FileScanTests(TestCase):
    """P5  POST /api/scans/<scan_id>/file/"""

    def setUp(self):
        self.project = make_project()
        self.user = self.project.created_by  # the runner is also a member of the target project
        self.version, self.page = make_version(self.project), make_page(self.project)
        self.scan = make_scan(self.user, target_url='https://example.com/shop', status='done')
        self.url = f'/api/scans/{self.scan.pk}/file/'
        self.body = {'version_id': self.version.pk, 'page_id': self.page.pk}

    def post(self, body=None, user=None, url=None):
        return api_client(user or self.user).post(url or self.url, self.body if body is None else body, format='json')

    def test_files_an_unfiled_scan_into_the_project(self):
        res = self.post()
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(sorted(res.data), SCAN_FIELDS)
        self.assertEqual((res.data['version_id'], res.data['page_id']), (self.version.pk, self.page.pk))
        self.assertIsNotNone(res.data['filed_at'])
        scan = Scan.objects.get(pk=self.scan.pk)
        self.assertEqual((scan.version_id, scan.page_id, scan.status, scan.target_url), (self.version.pk, self.page.pk, 'done', 'https://example.com/shop'))
        self.assertIsNotNone(scan.filed_at)

    def test_leaves_the_issues_alone(self):
        make_issue(self.scan, 1)
        self.post()
        self.assertEqual(self.scan.issues.count(), 1)

    def test_it_leaves_the_inbox_and_the_team_can_read_it(self):
        mate = make_user('mate')
        add_member(self.project.team, mate)
        self.assertEqual(api_client(mate).get(f'/api/scans/{self.scan.pk}/').status_code, 403)  # unfiled: only the runner
        self.post()
        self.assertEqual(api_client(self.user).get('/api/scans/?unfiled=true').data, [])
        self.assertEqual(api_client(mate).get(f'/api/scans/{self.scan.pk}/').status_code, 200)  # filed: follows the project
        self.assertEqual(api_client(make_user('stranger')).get(f'/api/scans/{self.scan.pk}/').status_code, 403)

    def test_queued_and_failed_scans_can_be_filed_too(self):
        for status in ['queued', 'running', 'failed']:
            with self.subTest(status=status):
                scan = make_scan(self.user, status=status)
                self.assertEqual(self.post(url=f'/api/scans/{scan.pk}/file/').status_code, 200)
                self.assertEqual(Scan.objects.get(pk=scan.pk).status, status)

    def test_a_filed_scan_cannot_be_filed_again(self):
        self.post()
        other_version, other_page = make_version(self.project), make_page(self.project, 'https://example.com/other')
        res = self.post({'version_id': other_version.pk, 'page_id': other_page.pk})
        self.assertEqual(res.status_code, 409)
        self.assertEqual(Scan.objects.get(pk=self.scan.pk).version_id, self.version.pk)  # unchanged

    def test_someone_elses_unfiled_scan_is_off_limits_even_for_a_teammate(self):
        mate = make_user('mate')
        add_member(self.project.team, mate)
        self.assertEqual(self.post(user=mate).status_code, 403)
        self.assertEqual(Scan.objects.get(pk=self.scan.pk).version_id, None)

    def test_the_target_project_must_be_one_you_belong_to(self):
        foreign = make_project()
        res = self.post({'version_id': make_version(foreign).pk, 'page_id': make_page(foreign).pk})
        self.assertEqual(res.status_code, 403)
        self.assertEqual(Scan.objects.get(pk=self.scan.pk).version_id, None)

    def test_version_and_page_must_belong_to_one_project(self):
        other = make_project()
        add_member(other.team, self.user)  # allowed to use both, but not to mix them
        res = self.post({'version_id': self.version.pk, 'page_id': make_page(other).pk})
        self.assertEqual(res.status_code, 400)
        self.assertIn('서로 다른 프로젝트', str(res.data))
        self.assertEqual(Scan.objects.get(pk=self.scan.pk).version_id, None)

    def test_both_ids_are_required_and_must_exist(self):
        bodies = [{}, {'version_id': self.version.pk}, {'page_id': self.page.pk}, {'version_id': None, 'page_id': None},
                  {'version_id': 999999, 'page_id': self.page.pk}, {'version_id': self.version.pk, 'page_id': 999999}, {'version_id': 'x', 'page_id': 'y'}]
        for body in bodies:
            with self.subTest(body=body):
                self.assertEqual(self.post(body).status_code, 400)
        self.assertEqual(Scan.objects.get(pk=self.scan.pk).version_id, None)

    def test_client_cannot_change_other_fields(self):
        res = self.post({**self.body, 'status': 'failed', 'target_url': 'https://evil.example', 'scanned_by': 999, 'filed_at': '2000-01-01T00:00:00Z'})
        self.assertEqual(res.status_code, 200)
        scan = Scan.objects.get(pk=self.scan.pk)
        self.assertEqual((scan.status, scan.target_url, scan.scanned_by_id), ('done', 'https://example.com/shop', self.user.pk))
        self.assertGreater(scan.filed_at.year, 2000)

    def test_permissions_and_methods(self):
        self.assertEqual(self.post(url='/api/scans/999999/file/').status_code, 404)
        self.assertIn(api_client().post(self.url, self.body, format='json').status_code, (401, 403))
        self.assertEqual(api_client(self.user).get(self.url).status_code, 405)


class FileScanServiceTests(TestCase):
    def test_a_stale_scan_object_cannot_overwrite_an_earlier_filing(self):
        """Two requests race: the second still holds the unfiled object, but the UPDATE only touches unfiled rows."""
        project = make_project()
        v1, p1 = make_version(project), make_page(project, 'https://example.com/a')
        v2, p2 = make_version(project), make_page(project, 'https://example.com/b')
        stale = make_scan(project.created_by)
        Scan.objects.filter(pk=stale.pk).update(version=v1, page=p1)  # someone else filed it meanwhile
        self.assertFalse(file_scan(stale, v2, p2))
        self.assertEqual(Scan.objects.get(pk=stale.pk).version_id, v1.pk)
        self.assertIsNone(stale.filed_at)  # the object is not touched when nothing was moved
