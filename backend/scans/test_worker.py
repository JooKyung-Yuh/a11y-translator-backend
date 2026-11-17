import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from django.core.management import call_command
from django.test import TestCase, override_settings

from projects.testing import make_user

from .fingerprint import fingerprint
from .models import Issue, IssueElement, Scan
from .runner import RunResult, ScanFailed
from .services import claim_next, complete_scan, fail_scan, process, requeue_running
from .signals import scan_completed
from .test_runner import INDEX, chrome_available, png_size
from .test_screenshot import PNG
from .testsite import closed_port, serve
from .tests import make_scan

RAW = json.loads((Path(__file__).parent / 'testdata' / 'axe_raw_sample.json').read_text(encoding='utf-8'))


def fake_run(calls=None, result=None):
    def run(url, standard, *, viewport_width):
        if calls is not None:
            calls.append((url, standard, viewport_width))
        return result or RunResult(raw=RAW, screenshot=PNG, page_height=2400)

    return run


class MediaMixin:
    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        override = override_settings(MEDIA_ROOT=str(self.root))
        override.enable()
        self.addCleanup(override.disable)

    def screenshot_path(self, scan):
        return self.root / 'scans' / str(scan.pk) / 'screenshot.png'


class ClaimTests(TestCase):
    def test_oldest_first_and_marked_running(self):
        first, second = make_scan(), make_scan()
        claimed = claim_next()
        self.assertEqual((claimed.pk, claimed.status), (first.pk, 'running'))
        first.refresh_from_db()
        self.assertEqual((first.status, Scan.objects.get(pk=second.pk).status), ('running', 'queued'))

    def test_each_scan_is_claimed_once(self):
        a, b = make_scan(), make_scan()
        self.assertEqual([claim_next().pk, claim_next().pk, claim_next()], [a.pk, b.pk, None])

    def test_nothing_to_do(self):
        self.assertIsNone(claim_next())
        make_scan(status='running'), make_scan(status='done'), make_scan(status='failed', error_message='x')
        self.assertIsNone(claim_next())

    def test_lost_race_moves_on_to_the_next_scan(self):
        first, second = make_scan(), make_scan()
        real_filter, calls = Scan.objects.filter, []

        def rival_wins_the_first_claim(*args, **kwargs):
            calls.append(kwargs)
            if len(calls) == 2:  # between "pick the oldest" and "claim it", another worker takes it
                real_filter(pk=first.pk).update(status='running')
            return real_filter(*args, **kwargs)

        with mock.patch.object(Scan.objects, 'filter', side_effect=rival_wins_the_first_claim):
            claimed = claim_next()
        self.assertEqual(claimed.pk, second.pk)

    def test_requeue_running(self):
        stuck, done, queued = make_scan(status='running'), make_scan(status='done'), make_scan()
        self.assertEqual(requeue_running(), 1)
        self.assertEqual([Scan.objects.get(pk=s.pk).status for s in (stuck, done, queued)], ['queued', 'done', 'queued'])


class ProcessTests(MediaMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.scan = make_scan(target_url='https://example.com/shop', status='running')

    def test_success_stores_everything(self):
        calls = []
        process(self.scan, run=fake_run(calls))
        self.scan.refresh_from_db()
        self.assertEqual((self.scan.status, self.scan.error_message, self.scan.page_height), ('done', None, 2400))
        self.assertEqual(calls, [('https://example.com/shop', 'wcag_2_1_aa', 1440)])
        self.assertEqual((self.scan.issues.count(), IssueElement.objects.count()), (7, 12))
        self.assertEqual(self.screenshot_path(self.scan).read_bytes(), PNG)
        self.assertEqual(self.scan.screenshot_url, f'scans/{self.scan.pk}/screenshot.png')

    def test_issues_match_the_parser_and_use_the_scan_url_for_fingerprints(self):
        process(self.scan, run=fake_run())
        label = Issue.objects.get(scan=self.scan, rule_id='label')
        self.assertEqual((label.issue_no, label.category, label.severity, label.wcag_criterion), (2, 'form_label', 'critical', '4.1.2'))
        self.assertEqual(label.fingerprint, fingerprint('label', 'https://example.com/shop'))
        hero = IssueElement.objects.get(css_selector='img.hero')
        self.assertEqual((hero.bbox_x, hero.bbox_y, hero.bbox_width, hero.bbox_height), (408, 75, 272, 218))
        self.assertIsNone(IssueElement.objects.get(css_selector='a.icon-only').bbox_x)

    def test_scan_completed_goes_out_after_commit_with_the_data_in_place(self):
        seen = []
        handler = lambda sender, scan, **kw: seen.append((scan.pk, scan.status, Issue.objects.filter(scan=scan).count()))
        scan_completed.connect(handler)
        self.addCleanup(scan_completed.disconnect, handler)
        with self.captureOnCommitCallbacks(execute=True):
            process(self.scan, run=fake_run())
        self.assertEqual(seen, [(self.scan.pk, 'done', 7)])

    def test_scan_failed_is_stored_for_the_user(self):
        seen = []
        handler = lambda sender, scan, **kw: seen.append(scan.pk)
        scan_completed.connect(handler)
        self.addCleanup(scan_completed.disconnect, handler)

        def run(*a, **kw):
            raise ScanFailed('사이트에 연결하지 못했어요. 주소를 확인해 주세요.')

        with self.captureOnCommitCallbacks(execute=True):
            process(self.scan, run=run)
        self.scan.refresh_from_db()
        self.assertEqual((self.scan.status, self.scan.error_message), ('failed', '사이트에 연결하지 못했어요. 주소를 확인해 주세요.'))
        self.assertEqual((self.scan.issues.count(), self.scan.screenshot_url, seen), (0, None, []))
        self.assertFalse(self.screenshot_path(self.scan).exists())

    def test_unexpected_error_becomes_a_generic_failure(self):
        def run(*a, **kw):
            raise RuntimeError('boom with internal details')

        with self.assertLogs('scans.services', level='ERROR'):
            process(self.scan, run=run)
        self.scan.refresh_from_db()
        self.assertEqual(self.scan.status, 'failed')
        self.assertNotIn('boom', self.scan.error_message)  # internals are logged, not shown to the user

    def test_long_message_is_cut_to_the_column(self):
        def run(*a, **kw):
            raise ScanFailed('x' * 900)

        process(self.scan, run=run)
        self.scan.refresh_from_db()
        self.assertEqual(len(self.scan.error_message), 500)

    def test_a_failed_save_leaves_nothing_behind(self):
        seen = []
        handler = lambda sender, scan, **kw: seen.append(scan.pk)
        scan_completed.connect(handler)
        self.addCleanup(scan_completed.disconnect, handler)
        with mock.patch.object(IssueElement.objects, 'bulk_create', side_effect=RuntimeError('disk full')), \
                self.assertLogs('scans.services', level='ERROR'), self.captureOnCommitCallbacks(execute=True):
            process(self.scan, run=fake_run())
        self.scan.refresh_from_db()
        self.assertEqual((self.scan.status, self.scan.screenshot_url), ('failed', None))
        self.assertEqual(self.scan.error_message, '검사 결과를 저장하지 못했어요. 잠시 후 다시 시도해 주세요.')
        self.assertEqual((Issue.objects.count(), IssueElement.objects.count(), seen), (0, 0, []))
        self.assertFalse(self.screenshot_path(self.scan).exists())  # the PNG written before the failure was removed

    def test_running_again_replaces_issues_instead_of_duplicating(self):
        process(self.scan, run=fake_run())
        Scan.objects.filter(pk=self.scan.pk).update(status='running')  # as if a crash left it half-way and it was requeued
        process(self.scan, run=fake_run())
        self.assertEqual((Issue.objects.filter(scan=self.scan).count(), IssueElement.objects.count()), (7, 12))

    def test_failing_never_overwrites_a_finished_scan(self):
        process(self.scan, run=fake_run())
        self.assertFalse(fail_scan(self.scan, 'late failure'))
        self.assertFalse(complete_scan(self.scan))
        self.scan.refresh_from_db()
        self.assertEqual((self.scan.status, self.scan.error_message), ('done', None))

    def test_screenshot_is_replaced_on_a_rerun_without_leftovers(self):
        process(self.scan, run=fake_run())
        Scan.objects.filter(pk=self.scan.pk).update(status='running')
        process(self.scan, run=fake_run(result=RunResult(raw=RAW, screenshot=PNG + b'x', page_height=2400)))
        self.assertEqual(self.screenshot_path(self.scan).read_bytes(), PNG + b'x')
        self.assertEqual(sorted(p.name for p in self.screenshot_path(self.scan).parent.iterdir()), ['screenshot.png'])


class CommandTests(MediaMixin, TestCase):
    def run_worker(self, *args):
        out = io.StringIO()
        call_command('run_scan_worker', '--once', *args, stdout=out)
        return out.getvalue()

    def test_drains_the_queue_and_exits(self):
        a, b, c = make_scan(), make_scan(), make_scan()
        with mock.patch('scans.services.run_scan', fake_run()):
            out = self.run_worker()
        self.assertEqual([Scan.objects.get(pk=s.pk).status for s in (a, b, c)], ['done'] * 3)
        self.assertEqual(out.count('-> done'), 3)

    def test_empty_queue_exits_at_once(self):
        self.assertEqual(self.run_worker(), '')

    def test_reports_failures_and_keeps_going(self):
        bad, good = make_scan(), make_scan()
        calls = []

        def run(url, standard, *, viewport_width):
            calls.append(url)
            if len(calls) == 1:
                raise ScanFailed('페이지가 빈 화면으로 열렸어요.')
            return RunResult(raw=RAW, screenshot=PNG, page_height=2400)

        with mock.patch('scans.services.run_scan', run):
            out = self.run_worker()
        self.assertEqual((Scan.objects.get(pk=bad.pk).status, Scan.objects.get(pk=good.pk).status), ('failed', 'done'))
        self.assertIn('-> failed (페이지가 빈 화면으로 열렸어요.)', out)

    def test_interrupted_scans_are_picked_up_again(self):
        stuck = make_scan(status='running')
        with mock.patch('scans.services.run_scan', fake_run()):
            out = self.run_worker()
        self.assertEqual(Scan.objects.get(pk=stuck.pk).status, 'done')
        self.assertIn('put 1 interrupted scan(s) back in the queue', out)


@unittest.skipUnless(chrome_available(), 'no Chrome / Chromium for Playwright on this machine')
@override_settings(SCAN_ALLOW_PRIVATE_HOSTS=True)  # the test site lives on 127.0.0.1
class EndToEndTests(MediaMixin, TestCase):
    """queued -> worker -> a real Chrome opens a real (local) page -> done, with the data the API serves."""

    def test_queued_scan_is_scanned_and_stored(self):
        base, _ = serve({'/': (200, {}, INDEX)}, self)
        scan = make_scan(target_url=base + '/')
        done = []
        handler = lambda sender, scan, **kw: done.append((scan.pk, Issue.objects.filter(scan=scan).count()))
        scan_completed.connect(handler)
        self.addCleanup(scan_completed.disconnect, handler)

        with self.captureOnCommitCallbacks(execute=True):
            call_command('run_scan_worker', '--once', stdout=io.StringIO())

        scan.refresh_from_db()
        self.assertEqual((scan.status, scan.error_message), ('done', None))
        rules = set(scan.issues.values_list('rule_id', flat=True))
        self.assertTrue({'image-alt', 'label', 'html-has-lang', 'color-contrast'} <= rules, rules)
        self.assertEqual(done, [(scan.pk, scan.issues.count())])
        png = self.screenshot_path(scan).read_bytes()
        self.assertEqual(png_size(png), (1440, scan.page_height))
        pic = IssueElement.objects.get(css_selector='#pic')
        self.assertEqual((pic.bbox_width, pic.bbox_height), (200, 100))
        self.assertTrue(all(len(i.fingerprint) == 64 for i in scan.issues.all()))

    def test_unreachable_site_is_a_failed_scan_with_a_reason(self):
        scan = make_scan(target_url=f'http://127.0.0.1:{closed_port()}/')
        call_command('run_scan_worker', '--once', stdout=io.StringIO())
        scan.refresh_from_db()
        self.assertEqual(scan.status, 'failed')
        self.assertIn('연결하지 못했어요', scan.error_message)
        self.assertEqual(scan.issues.count(), 0)

    def test_a_scan_of_an_internal_address_is_refused_by_the_worker_too(self):
        base, server = serve({'/': (200, {}, INDEX)}, self)
        scan = make_scan(target_url=base + '/')  # as if it slipped past the S1 check
        with override_settings(SCAN_ALLOW_PRIVATE_HOSTS=False):
            call_command('run_scan_worker', '--once', stdout=io.StringIO())
        scan.refresh_from_db()
        self.assertEqual((scan.status, server.hits), ('failed', []))
        self.assertIn('내부망', scan.error_message)
