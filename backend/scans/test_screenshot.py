import tempfile
from pathlib import Path

from django.test import TestCase, override_settings

from projects.testing import add_member, api_client, make_page, make_project, make_user, make_version

from .tests import make_scan

# a valid 1x1 PNG
PNG = bytes.fromhex('89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d4944415478da63f8ffff3f0005fe02fea7d6f8a30000000049454e44ae426082')


def body(response) -> bytes:
    data = b''.join(response.streaming_content)
    response.close()  # release the file handle (Windows cannot delete an open file)
    return data


class ScreenshotTests(TestCase):
    """S5  GET /api/scans/<scan_id>/screenshot/"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        override = override_settings(MEDIA_ROOT=str(self.root))
        override.enable()
        self.addCleanup(override.disable)

        self.owner = make_user('owner')
        self.scan = make_scan(self.owner, screenshot_url='scans/1/screenshot.png')
        (self.root / 'scans' / '1').mkdir(parents=True)
        (self.root / 'scans' / '1' / 'screenshot.png').write_bytes(PNG)
        self.url = f'/api/scans/{self.scan.pk}/screenshot/'

    def test_owner_gets_the_png(self):
        res = api_client(self.owner).get(self.url)
        self.assertEqual((res.status_code, res['Content-Type']), (200, 'image/png'))
        self.assertIn('private', res['Cache-Control'])
        self.assertEqual(body(res), PNG)

    def test_img_tag_and_strict_accept_headers_work(self):
        for accept in ['image/png', 'image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8', 'text/html']:
            with self.subTest(accept=accept):
                res = api_client(self.owner).get(self.url, HTTP_ACCEPT=accept)
                self.assertEqual(res.status_code, 200)
                self.assertEqual(body(res), PNG)

    def test_access_follows_the_scan(self):
        self.assertEqual(api_client(make_user('stranger')).get(self.url).status_code, 403)  # unfiled: owner only
        self.assertIn(api_client().get(self.url).status_code, (401, 403))
        project = make_project()
        member = make_user('member')
        add_member(project.team, member)
        filed = make_scan(project.created_by, version=make_version(project), page=make_page(project), screenshot_url='scans/1/screenshot.png')
        url = f'/api/scans/{filed.pk}/screenshot/'
        res = api_client(member).get(url)
        self.assertEqual((res.status_code, body(res)), (200, PNG))
        self.assertEqual(api_client(make_user('stranger')).get(url).status_code, 403)

    def test_errors_are_json_even_with_an_image_accept_header(self):
        res = api_client(make_user('stranger')).get(self.url, HTTP_ACCEPT='image/png')
        self.assertEqual((res.status_code, res['Content-Type']), (403, 'application/json'))

    def test_404_when_there_is_nothing_to_serve(self):
        client = api_client(self.owner)
        self.assertEqual(client.get('/api/scans/999999/screenshot/').status_code, 404)  # no such scan
        no_capture = make_scan(self.owner)
        self.assertEqual(client.get(f'/api/scans/{no_capture.pk}/screenshot/').status_code, 404)
        gone = make_scan(self.owner, screenshot_url='scans/2/screenshot.png')  # row says yes, disk says no
        self.assertEqual(client.get(f'/api/scans/{gone.pk}/screenshot/').status_code, 404)

    def test_stored_path_cannot_escape_media_root(self):
        (self.root.parent / 'secret.txt').write_bytes(b'secret')
        self.addCleanup((self.root.parent / 'secret.txt').unlink)
        outside_absolute = str(self.root.parent / 'secret.txt')
        for value in ['../secret.txt', 'scans/../../secret.txt', outside_absolute]:
            with self.subTest(value=value):
                scan = make_scan(self.owner, screenshot_url=value)
                self.assertEqual(api_client(self.owner).get(f'/api/scans/{scan.pk}/screenshot/').status_code, 404)

    def test_scan_json_exposes_the_url_not_the_path(self):
        client = api_client(self.owner)
        self.assertEqual(client.get(f'/api/scans/{self.scan.pk}/').data['screenshot_url'], self.url)
        no_capture = make_scan(self.owner)
        self.assertIsNone(client.get(f'/api/scans/{no_capture.pk}/').data['screenshot_url'])
