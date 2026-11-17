"""Runs the real scan runner against small local sites with a real Chrome (skipped when Chrome is missing)."""
import struct
import time
import unittest
from unittest import mock

from django.test import SimpleTestCase, override_settings

from . import runner
from .parse import parse_axe
from .runner import BLANK_PAGE, ScanFailed, run_scan
from .testsite import closed_port, serve
from .urlguard import PRIVATE, BlockedUrl

GIF = 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7'
INDEX = f"""<!doctype html><html><head><meta charset="utf-8"><title>Test page</title></head><body>
<h1>Hello accessibility</h1>
<p id="low" style="color:#cccccc;background:#ffffff">This low contrast text is hard to read for many people.</p>
<img id="pic" src="{GIF}" width="200" height="100">
<input type="text" id="name">
<p>Enough ordinary text so that the page is clearly not empty, with a link to <a href="/other">another page</a>.</p>
</body></html>""".encode()
TALL = f"""<!doctype html><html lang="en"><head><title>Tall</title></head><body>
<h1>Tall page</h1><p>Some text near the top of the page.</p><p>More text.</p>
<div style="height:2800px"></div>
<img id="far" src="{GIF}" width="50" height="50"><p>The end of the page.</p>
</body></html>""".encode()
BLANK = b'<!doctype html><html><body></body></html>'


def chrome_available() -> bool:
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            p.chromium.launch(channel=runner.browser_channel(), headless=True).close()
        return True
    except Exception:
        return False


def png_size(data: bytes) -> tuple[int, int]:
    assert data[:8] == b'\x89PNG\r\n\x1a\n', 'not a PNG'
    return struct.unpack('>II', data[16:24])


@override_settings(SCAN_ALLOW_PRIVATE_HOSTS=True)  # the test sites live on 127.0.0.1
class RunnerTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not chrome_available():
            raise unittest.SkipTest('no Chrome / Chromium for Playwright on this machine')

    def site(self, **routes):
        return serve({'/' + k.replace('_', '-') if k != 'index' else '/': v for k, v in routes.items()}, self)

    # --- what a scan returns -------------------------------------------------------------------

    def test_scan_result(self):
        base, _ = self.site(index=(200, {}, INDEX))
        result = run_scan(base + '/', 'wcag_2_1_aa')
        rules = {v['id'] for v in result.raw['violations']}
        self.assertTrue({'image-alt', 'label', 'html-has-lang', 'color-contrast'} <= rules, rules)
        self.assertEqual((result.raw['title'], result.raw['viewport']['w']), ('Test page', 1440))
        self.assertGreater(result.raw['passes'], 5)
        self.assertGreaterEqual(result.raw['elementCount'], 5)
        self.assertEqual(png_size(result.screenshot), (1440, result.page_height))
        self.assertGreaterEqual(result.page_height, runner.VIEWPORT_HEIGHT)

    def test_elements_come_with_page_coordinates(self):
        base, _ = self.site(index=(200, {}, INDEX))
        result = run_scan(base + '/', 'wcag_2_1_aa')
        issues = {i.rule_id: i for i in parse_axe(result.raw, base + '/', page_height=result.page_height)}
        pic = issues['image-alt'].elements[0]
        self.assertEqual(pic.css_selector, '#pic')
        x, y, w, h = pic.bbox
        self.assertEqual((w, h), (200, 100))
        self.assertTrue(0 <= x < 1440 and 0 <= y < result.page_height)
        self.assertEqual(issues['label'].elements[0].css_selector, '#name')
        self.assertEqual(issues['html-has-lang'].category, 'other')
        self.assertEqual(issues['color-contrast'].wcag_criterion, '1.4.3')

    def test_standard_limits_the_rules(self):
        base, _ = self.site(index=(200, {}, INDEX))
        a_only = {v['id'] for v in run_scan(base + '/', 'wcag_2_0_a').raw['violations']}
        aa = {v['id'] for v in run_scan(base + '/', 'wcag_2_1_aa').raw['violations']}
        self.assertNotIn('color-contrast', a_only)  # contrast is a level AA rule
        self.assertIn('color-contrast', aa)
        self.assertTrue({'image-alt', 'label'} <= a_only)

    def test_unsupported_standard(self):
        with self.assertRaisesMessage(ScanFailed, '지원하지 않는 검사 기준'):
            run_scan('http://127.0.0.1:1/', 'kwcag_2_2')

    def test_page_with_a_strict_csp_can_still_be_scanned(self):
        base, _ = self.site(index=(200, {'Content-Security-Policy': "script-src 'none'"}, INDEX))
        self.assertIn('image-alt', {v['id'] for v in run_scan(base + '/', 'wcag_2_1_aa').raw['violations']})

    # --- tall pages ----------------------------------------------------------------------------

    def test_screenshot_covers_the_whole_page(self):
        base, _ = self.site(index=(200, {}, TALL))
        result = run_scan(base + '/', 'wcag_2_1_aa')
        self.assertGreaterEqual(result.page_height, 2900)
        self.assertEqual(png_size(result.screenshot), (1440, result.page_height))
        far = parse_axe(result.raw, base + '/', page_height=result.page_height)[0].elements[0]
        self.assertEqual(far.css_selector, '#far')
        self.assertGreaterEqual(far.bbox[1], 2800)  # far below the first screen, still on the capture

    def test_height_cap_leaves_lower_elements_without_a_box(self):
        base, _ = self.site(index=(200, {}, TALL))
        with mock.patch.object(runner, 'MAX_PAGE_HEIGHT', 1500):
            result = run_scan(base + '/', 'wcag_2_1_aa')
        self.assertEqual((result.page_height, png_size(result.screenshot)), (1500, (1440, 1500)))
        far = parse_axe(result.raw, base + '/', page_height=result.page_height)[0].elements[0]
        self.assertIsNone(far.bbox)  # schema: outside the capture -> all bbox columns NULL

    # --- failures ------------------------------------------------------------------------------

    def test_blank_page_is_a_failure_not_a_clean_result(self):
        base, _ = self.site(index=(200, {}, BLANK))
        with self.assertRaisesMessage(ScanFailed, BLANK_PAGE):
            run_scan(base + '/', 'wcag_2_1_aa')

    def test_http_error_status(self):
        base, _ = self.site(index=(200, {}, INDEX))
        with self.assertRaisesMessage(ScanFailed, '응답 코드 404'):
            run_scan(base + '/missing', 'wcag_2_1_aa')

    def test_forbidden_mentions_bots(self):
        base, _ = self.site(index=(403, {}, b'no'))
        with self.assertRaisesMessage(ScanFailed, '봇 접근'):
            run_scan(base + '/', 'wcag_2_1_aa')

    def test_connection_refused(self):
        with self.assertRaisesMessage(ScanFailed, '연결하지 못했어요'):
            run_scan(f'http://127.0.0.1:{closed_port()}/', 'wcag_2_1_aa')

    def test_page_that_never_answers(self):
        base, _ = self.site(hang=lambda: (time.sleep(4), (200, {}, INDEX))[1])
        with mock.patch.object(runner, 'GOTO_TIMEOUT_MS', 1000), self.assertRaisesMessage(ScanFailed, '안에 열리지 않았어요'):
            run_scan(base + '/hang', 'wcag_2_1_aa')

    def test_redirect_to_an_allowed_page_works(self):
        base, server = self.site(index=(200, {}, INDEX), go=(302, {'Location': '/'}, b''))
        result = run_scan(base + '/go', 'wcag_2_1_aa')
        self.assertEqual(result.raw['url'], base + '/')
        self.assertEqual(server.hits[:2], ['/go', '/'])  # Chrome may also ask for /favicon.ico

    # --- SSRF: the boundary must hold for what the browser does, not only for the typed URL -------

    def test_default_policy_refuses_every_spelling_of_localhost_and_never_connects(self):
        base, server = self.site(index=(200, {}, INDEX))
        port = base.rsplit(':', 1)[1]
        urls = [f'http://127.0.0.1:{port}/', f'http://localhost:{port}/', f'http://2130706433:{port}/', f'http://0x7f.1:{port}/',
                f'http://[::ffff:7f00:1]:{port}/', f'https://127.0.0.1:{port}/']  # the last one goes through CONNECT
        with override_settings(SCAN_ALLOW_PRIVATE_HOSTS=False):
            for url in urls:
                with self.subTest(url=url), self.assertRaisesMessage(ScanFailed, PRIVATE):
                    run_scan(url, 'wcag_2_1_aa')
        self.assertEqual(server.hits, [])  # not one connection reached the server

    def test_loopback_does_not_skip_the_proxy(self):
        """Chrome exempts localhost from proxies by default; if that ever came back, the scan would reach 127.0.0.1 directly."""
        base, server = self.site(index=(200, {}, INDEX))
        with override_settings(SCAN_ALLOW_PRIVATE_HOSTS=False), self.assertRaises(ScanFailed):
            run_scan(base + '/', 'wcag_2_1_aa')
        self.assertEqual(server.hits, [])

    def victim(self):
        base, server = self.site(index=(200, {}, b'secret'), pixel=(200, {'Content-Type': 'image/gif'}, b'GIF89a'))
        port = int(base.rsplit(':', 1)[1])

        def policy(host, target_port):
            if target_port == port:
                raise BlockedUrl('내부 주소로 이동하는 페이지는 검사할 수 없어요.')
            return ['127.0.0.1']

        return base, server, policy

    def test_redirect_into_a_blocked_address_is_stopped(self):
        """The case that slipped through a request-hook design: the browser follows redirects itself."""
        victim_base, victim, policy = self.victim()
        base, _ = self.site(index=(200, {}, INDEX), evil=(302, {'Location': victim_base + '/'}, b''))
        with self.assertRaisesMessage(ScanFailed, '내부 주소로 이동'):
            run_scan(base + '/evil', 'wcag_2_1_aa', policy=policy)
        self.assertEqual(victim.hits, [])

    def test_every_hop_of_a_redirect_chain_is_checked(self):
        victim_base, victim, policy = self.victim()
        base, _ = self.site(index=(200, {}, INDEX), hop1=(302, {'Location': '/hop2'}, b''), hop2=(301, {'Location': victim_base + '/'}, b''))
        with self.assertRaisesMessage(ScanFailed, '내부 주소로 이동'):
            run_scan(base + '/hop1', 'wcag_2_1_aa', policy=policy)
        self.assertEqual(victim.hits, [])

    def test_sub_resources_from_blocked_addresses_are_not_fetched(self):
        victim_base, victim, policy = self.victim()
        page = INDEX.replace(b'</body>', f'<img src="{victim_base}/pixel" alt="x"><script src="{victim_base}/s.js"></script></body>'.encode())
        base, _ = self.site(index=(200, {}, page))
        result = run_scan(base + '/', 'wcag_2_1_aa', policy=policy)  # the page itself is fine
        self.assertIn('image-alt', {v['id'] for v in result.raw['violations']})
        self.assertEqual(victim.hits, [])

    def test_fetch_from_page_script_to_a_blocked_address_fails(self):
        victim_base, victim, policy = self.victim()
        page = INDEX.replace(b'</body>', f'<script>fetch("{victim_base}/").then(r => r.text()).then(t => document.title = "LEAK:" + t).catch(() => {{}})</script></body>'.encode())
        base, _ = self.site(index=(200, {}, page))
        result = run_scan(base + '/', 'wcag_2_1_aa', policy=policy)
        self.assertNotIn('LEAK', result.raw['title'])
        self.assertEqual(victim.hits, [])

    def test_unknown_site(self):
        with self.assertRaisesMessage(ScanFailed, '사이트를 찾지 못했어요'):
            run_scan('http://no-such-host.invalid/', 'wcag_2_1_aa')


class FriendlyErrorTests(SimpleTestCase):
    def test_wording(self):
        cases = {
            'net::ERR_NAME_NOT_RESOLVED at http://x': '사이트를 찾지 못했어요',
            'net::ERR_CONNECTION_REFUSED': '연결하지 못했어요',
            'net::ERR_CERT_AUTHORITY_INVALID': '인증서',
            'Timeout 25000ms exceeded.': '25초 안에',
            'Error: axe-timeout': '너무 오래 걸려서',
            'something odd\nwith details': 'something odd',
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertIn(expected, runner.friendly_error(Exception(text)))

    def test_message_fits_the_column(self):
        self.assertLessEqual(len(runner.friendly_error(Exception('x' * 1000))), 200)
