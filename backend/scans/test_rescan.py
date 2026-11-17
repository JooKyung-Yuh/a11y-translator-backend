"""Scanning a saved copy again as a scan: the service, the management command, and the whole path with a real browser."""
import copy
import io
from pathlib import Path
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from .models import Issue, Scan
from .runner import RunResult, ScanFailed
from .services import InvalidScanRequest, claim_next, compare_scans, process, rescan_from_snapshot
from .signals import scan_completed
from .test_replay import stop
from .test_snapshot import ROUTES, result_with_snapshot
from .testsite import PNG, RAW, MediaMixin, RealBrowserMixin, fake_run, png_size, serve
from .tests import make_scan


class RescanTestCase(MediaMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.original = make_scan(target_url='https://example.com/shop', status='running')
        process(self.original, run=fake_run(result=result_with_snapshot(b'PK-fake')))
        self.original.refresh_from_db()
        self.assertEqual((self.original.status, self.original.snapshot_url), ('done', f'scans/{self.original.pk}/snapshot.zip'))


class RescanFromSnapshotTests(RescanTestCase):
    def test_creates_a_new_finished_scan_from_the_copy(self):
        kwargs = []
        again = rescan_from_snapshot(self.original, run=fake_run(kwargs=kwargs))
        again.refresh_from_db()
        self.assertNotEqual(again.pk, self.original.pk)
        self.assertEqual((again.status, again.error_message), ('done', None))
        self.assertEqual((again.target_url, again.wcag_standard, again.viewport_width, again.scanned_by_id),
                         (self.original.target_url, self.original.wcag_standard, self.original.viewport_width, self.original.scanned_by_id))
        self.assertEqual((again.version_id, again.page_id), (None, None))  # unfiled: the original keeps its place
        self.assertEqual(again.issues.count(), 7)
        self.assertEqual((self.root / again.screenshot_url).read_bytes(), PNG)  # its own screenshot
        self.assertEqual(kwargs, [{'replay_from': self.root / self.original.snapshot_url}])  # served from the copy, nothing recorded

    def test_it_keeps_pointing_at_the_same_copy_and_stores_no_new_one(self):
        again = rescan_from_snapshot(self.original, run=fake_run())
        again.refresh_from_db()
        self.assertEqual(again.snapshot_url, self.original.snapshot_url)
        self.assertFalse((self.root / 'scans' / str(again.pk) / 'snapshot.zip').exists())
        self.assertEqual((self.root / self.original.snapshot_url).read_bytes(), b'PK-fake')  # the copy itself is untouched

    def test_the_original_is_left_alone(self):
        rescan_from_snapshot(self.original, run=fake_run())
        self.original.refresh_from_db()
        self.assertEqual((self.original.status, self.original.snapshot_url, self.original.issues.count()), ('done', f'scans/{self.original.pk}/snapshot.zip', 7))

    def test_it_is_not_left_in_the_worker_queue(self):
        rescan_from_snapshot(self.original, run=fake_run())
        self.assertIsNone(claim_next())  # a worker must never scan this one against the live site

    def test_scan_completed_is_announced_like_for_any_scan(self):
        seen = []
        handler = lambda sender, scan, **kw: seen.append(scan.pk)
        scan_completed.connect(handler)
        self.addCleanup(scan_completed.disconnect, handler)
        with self.captureOnCommitCallbacks(execute=True):
            again = rescan_from_snapshot(self.original, run=fake_run())
        self.assertEqual(seen, [again.pk])

    def test_a_failing_replay_is_a_failed_scan_with_the_reason(self):
        def run(*args, **kwargs):
            raise ScanFailed('저장된 사본으로 이 페이지를 열 수 없어요.')

        again = rescan_from_snapshot(self.original, run=run)
        again.refresh_from_db()
        self.assertEqual((again.status, again.error_message, again.issues.count()), ('failed', '저장된 사본으로 이 페이지를 열 수 없어요.', 0))
        self.assertEqual(again.snapshot_url, self.original.snapshot_url)  # still points at the copy, so it can be tried again

    def test_refuses_when_there_is_no_usable_copy(self):
        count = Scan.objects.count()
        no_copy = make_scan(status='done')
        with self.assertRaisesMessage(InvalidScanRequest, '저장된 사본이 없어요'):
            rescan_from_snapshot(no_copy)
        (self.root / self.original.snapshot_url).unlink()
        with self.assertRaisesMessage(InvalidScanRequest, '사본 파일을 찾을 수 없어요'):
            rescan_from_snapshot(self.original)
        outside = make_scan(status='done', snapshot_url='../../etc/passwd')  # a stored path can never reach outside MEDIA_ROOT
        with self.assertRaisesMessage(InvalidScanRequest, '사본 파일을 찾을 수 없어요'):
            rescan_from_snapshot(outside)
        self.assertEqual(Scan.objects.count(), count + 2)  # only the two scans made here; no replay scan was created


class CompareScansTests(RescanTestCase):
    def test_identical_scans(self):
        again = rescan_from_snapshot(self.original, run=fake_run())
        diff = compare_scans(self.original, again)
        self.assertEqual((len(diff['same']), diff['only_before'], diff['only_after']), (7, [], []))

    def test_what_changed(self):
        raw = copy.deepcopy(RAW)
        raw['violations'] = [v for v in raw['violations'] if v['id'] != 'link-name']
        raw['violations'].append({'id': 'frame-title', 'impact': 'serious', 'help': 'Frames must have title', 'description': 'd', 'helpUrl': '', 'tags': ['wcag2a', 'wcag412'], 'nodeCount': 1,
                                  'nodes': [{'target': ['iframe'], 'html': '<iframe>', 'failureSummary': '', 'rect': None}]})
        again = rescan_from_snapshot(self.original, run=fake_run(result=RunResult(raw=raw, screenshot=PNG, page_height=2400)))
        diff = compare_scans(self.original, again)
        self.assertEqual((diff['only_before'], diff['only_after'], len(diff['same'])), (['link-name'], ['frame-title'], 6))


class CommandTests(RescanTestCase):
    def run_command(self, *args):
        out = io.StringIO()
        call_command('rescan_snapshot', *args, stdout=out)
        return out.getvalue()

    def test_prints_the_comparison(self):
        with mock.patch('scans.services.run_scan', fake_run()):
            out = self.run_command(self.original.pk)
        self.assertIn(f'scan {self.original.pk} (copy of https://example.com/shop) -> new scan', out)
        self.assertIn('done', out)
        self.assertIn('same issues: 7', out)
        self.assertIn('only in the original: (none)', out)
        self.assertIn('only in the replay:   (none)', out)

    def test_names_the_differences(self):
        raw = copy.deepcopy(RAW)
        raw['violations'] = [v for v in raw['violations'] if v['id'] != 'label']
        with mock.patch('scans.services.run_scan', fake_run(result=RunResult(raw=raw, screenshot=PNG, page_height=2400))):
            out = self.run_command(self.original.pk)
        self.assertIn('same issues: 6', out)
        self.assertIn('only in the original: label', out)

    def test_errors(self):
        with self.assertRaisesMessage(CommandError, 'does not exist'):
            self.run_command(999999)
        with self.assertRaisesMessage(CommandError, '저장된 사본이 없어요'):
            self.run_command(make_scan(status='done').pk)

    def test_a_failed_replay_is_an_error_with_the_reason(self):
        def run(*args, **kwargs):
            raise ScanFailed('저장된 사본으로 이 페이지를 열 수 없어요.')

        with mock.patch('scans.services.run_scan', run), self.assertRaisesMessage(CommandError, '저장된 사본으로 이 페이지를 열 수 없어요.'):
            self.run_command(self.original.pk)
        self.assertEqual(Scan.objects.exclude(pk=self.original.pk).get().status, 'failed')  # the attempt is on record


@override_settings(SCAN_ALLOW_PRIVATE_HOSTS=True)  # the test site lives on 127.0.0.1
class EndToEndTests(RealBrowserMixin, MediaMixin, TestCase):
    """queue -> worker saves a copy -> the site goes away -> rescan_snapshot gives the same screen and the same issues."""

    def test_the_saved_copy_reproduces_the_scan_after_the_site_is_gone(self):
        base, server = serve(dict(ROUTES), self)
        original = make_scan(target_url=base + '/')
        call_command('run_scan_worker', '--once', stdout=io.StringIO())
        original.refresh_from_db()
        self.assertEqual(original.status, 'done')
        self.assertGreaterEqual(original.issues.count(), 3)  # image-alt, label, html-has-lang
        stop(server)  # the site is now unreachable

        out = io.StringIO()
        call_command('rescan_snapshot', original.pk, stdout=out)

        again = Scan.objects.exclude(pk=original.pk).get()
        self.assertEqual(again.status, 'done')
        self.assertEqual(f'same issues: {original.issues.count()}', next(l.strip() for l in out.getvalue().splitlines() if 'same issues' in l))
        self.assertIn('only in the original: (none)', out.getvalue())
        self.assertIn('only in the replay:   (none)', out.getvalue())
        self.assertEqual(set(original.issues.values_list('fingerprint', flat=True)), set(again.issues.values_list('fingerprint', flat=True)))
        self.assertEqual(again.page_height, original.page_height)
        shot = lambda s: png_size(Path(self.root / s.screenshot_url).read_bytes())
        self.assertEqual(shot(again), shot(original))
        late = Issue.objects.get(scan=again, rule_id='image-alt').elements.values_list('css_selector', flat=True)
        self.assertIn('#late', late)  # the image that only exists because of a recorded XHR
