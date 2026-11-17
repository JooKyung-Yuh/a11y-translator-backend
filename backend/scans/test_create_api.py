import socket
from unittest import mock

from django.test import TestCase

from projects.testing import add_member, api_client, make_page, make_project, make_user, make_version

from .models import Scan
from .services import claim_next, process
from .testsite import MediaMixin, fake_run


def resolves_to(*addresses):
    infos = [(socket.AF_INET6 if ':' in a else socket.AF_INET, socket.SOCK_STREAM, 6, '', (a, 0)) for a in addresses]
    return mock.patch('scans.urlguard.socket.getaddrinfo', return_value=infos)


class ScanCreateTests(MediaMixin, TestCase):
    """S1  POST /api/scans/"""

    def setUp(self):
        super().setUp()  # MediaMixin: MEDIA_ROOT points at a temp folder, so nothing is written to the real media/
        self.user = make_user('runner')
        self.url = '/api/scans/'
        dns = resolves_to('93.184.216.34')  # every name resolves to a public address
        dns.start()
        self.addCleanup(dns.stop)
        no_browser = mock.patch('scans.services.run_scan', side_effect=AssertionError('S1 must only queue, never scan'))
        no_browser.start()
        self.addCleanup(no_browser.stop)

    def post(self, body, user=None):
        return api_client(user or self.user).post(self.url, body, format='json')

    def test_queues_an_unfiled_scan(self):
        res = self.post({'target_url': 'Example.com/shop/'})
        self.assertEqual(res.status_code, 201, res.content)
        d = res.data
        self.assertEqual((d['status'], d['target_url'], d['version_id'], d['page_id'], d['scanned_by']), ('queued', 'https://example.com/shop', None, None, self.user.pk))
        self.assertEqual((d['wcag_standard'], d['viewport_width'], d['page_height'], d['screenshot_url'], d['error_message'], d['filed_at']), ('wcag_2_1_aa', 1440, None, None, None, None))
        self.assertEqual(Scan.objects.get(pk=d['scan_id']).status, 'queued')

    def test_queues_a_scan_straight_into_a_project(self):
        project = make_project()
        version, page = make_version(project), make_page(project, 'https://example.com/shop')
        res = self.post({'target_url': 'https://example.com/shop', 'version_id': version.pk, 'page_id': page.pk}, user=project.created_by)
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual((res.data['version_id'], res.data['page_id'], res.data['filed_at']), (version.pk, page.pk, None))

    def test_explicit_nulls_mean_unfiled(self):
        res = self.post({'target_url': 'example.com', 'version_id': None, 'page_id': None})
        self.assertEqual((res.status_code, res.data['version_id']), (201, None))

    def test_bad_urls_are_400_with_a_readable_message(self):
        for url in ['', '   ', 'intranet', 'ftp://example.com', 'javascript:alert(1)', 'https://user:pw@example.com', 'https://', 'a' * 2100]:
            with self.subTest(url=url[:30]):
                res = self.post({'target_url': url})
                self.assertEqual(res.status_code, 400)
                self.assertIn('target_url', res.data)
        self.assertEqual(self.post({}).status_code, 400)
        self.assertIn('도메인을 확인해 주세요', self.post({'target_url': 'intranet'}).data['target_url'][0])
        self.assertEqual(Scan.objects.count(), 0)

    def test_internal_addresses_are_refused_up_front(self):
        for url in ['http://127.0.0.1/', 'http://127.0.0.1:8000/admin/', 'http://10.0.0.5/', 'http://192.168.0.1/', 'http://169.254.169.254/latest/meta-data/',
                    'http://0x7f.0.0.1/', 'http://127.1.2.3/', 'http://0177.0.0.1/', 'http://localhost/', 'http://100.64.0.1/']:
            with self.subTest(url=url), resolves_to('127.0.0.1'):
                res = self.post({'target_url': url})
                self.assertEqual(res.status_code, 400, url)
        with resolves_to('127.0.0.1'):
            self.assertIn('내부망', self.post({'target_url': 'http://127.0.0.1/'}).data['target_url'][0])
        self.assertEqual(Scan.objects.count(), 0)

    def test_a_name_that_resolves_to_a_private_address_is_refused(self):
        with resolves_to('10.0.0.5'):
            self.assertEqual(self.post({'target_url': 'https://evil.example.com/'}).status_code, 400)
        with resolves_to('93.184.216.34', '169.254.169.254'):  # one private answer is enough
            self.assertEqual(self.post({'target_url': 'https://evil.example.com/'}).status_code, 400)
        self.assertEqual(Scan.objects.count(), 0)

    def test_version_and_page_go_together(self):
        project = make_project()
        version, page = make_version(project), make_page(project)
        user = project.created_by
        for body in [{'version_id': version.pk}, {'page_id': page.pk}]:
            with self.subTest(body=body):
                self.assertEqual(self.post({'target_url': 'example.com', **body}, user=user).status_code, 400)

    def test_version_and_page_must_belong_to_one_project(self):
        a, b = make_project(), make_project()
        user = a.created_by
        add_member(b.team, user)  # the user may use both projects, but not mix them
        res = self.post({'target_url': 'example.com', 'version_id': make_version(a).pk, 'page_id': make_page(b).pk}, user=user)
        self.assertEqual(res.status_code, 400)
        self.assertIn('서로 다른 프로젝트', str(res.data))

    def test_unknown_ids_are_400(self):
        project = make_project()
        res = self.post({'target_url': 'example.com', 'version_id': 999999, 'page_id': make_page(project).pk}, user=project.created_by)
        self.assertEqual(res.status_code, 400)
        res = self.post({'target_url': 'example.com', 'version_id': make_version(project).pk, 'page_id': 999999}, user=project.created_by)
        self.assertEqual(res.status_code, 400)

    def test_cannot_queue_into_a_project_you_are_not_in(self):
        project = make_project()
        body = {'target_url': 'example.com', 'version_id': make_version(project).pk, 'page_id': make_page(project).pk}
        self.assertEqual(self.post(body).status_code, 403)
        self.assertEqual(Scan.objects.count(), 0)

    def test_client_cannot_set_server_fields(self):
        res = self.post({'target_url': 'example.com', 'status': 'done', 'scanned_by': 999, 'wcag_standard': 'wcag_2_2_aa', 'viewport_width': 320,
                         'error_message': 'x', 'screenshot_url': 'scans/1/screenshot.png', 'filed_at': '2026-01-01T00:00:00Z'})
        self.assertEqual(res.status_code, 201)
        scan = Scan.objects.get()
        self.assertEqual((scan.status, scan.scanned_by_id, scan.wcag_standard, scan.viewport_width, scan.error_message, scan.screenshot_url, scan.filed_at),
                         ('queued', self.user.pk, 'wcag_2_1_aa', 1440, None, None, None))

    def test_permissions_and_methods(self):
        self.assertIn(api_client().post(self.url, {'target_url': 'example.com'}, format='json').status_code, (401, 403))
        self.assertEqual(Scan.objects.count(), 0)

    def test_the_queued_scan_is_picked_up_and_readable_through_the_api(self):
        """S1 -> worker -> S2 / S3: the whole path with the scan runner faked."""
        res = self.post({'target_url': 'example.com/shop'})
        scan_id = res.data['scan_id']
        client = api_client(self.user)
        self.assertEqual(client.get(f'/api/scans/{scan_id}/').data['status'], 'queued')

        scan = claim_next()
        self.assertEqual((scan.pk, client.get(f'/api/scans/{scan_id}/').data['status']), (scan_id, 'running'))
        process(scan, run=fake_run())
        data = client.get(f'/api/scans/{scan_id}/').data
        self.assertEqual((data['status'], data['summary']['issue_count'], data['screenshot_url']), ('done', 7, f'/api/scans/{scan_id}/screenshot/'))
        self.assertEqual(len(client.get(f'/api/scans/{scan_id}/issues/').data), 7)
        shot = client.get(f'/api/scans/{scan_id}/screenshot/')
        self.assertEqual(shot.status_code, 200)
        shot.close()
