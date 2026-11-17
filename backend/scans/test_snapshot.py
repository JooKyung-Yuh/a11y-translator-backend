"""Page copies: recorded while a scan runs, stored with the scan."""
import io
import json
import tempfile
import zipfile
from pathlib import Path
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings

from . import runner, storage
from .models import Issue, Scan
from .runner import RunResult, ScanFailed, run_scan
from .services import process
from .testsite import PNG, RAW, MediaMixin, RealBrowserMixin, fake_run, serve
from .tests import make_scan

GIF = 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7'
# a page whose second image only exists after /app.js fetched /data.json: a copy must keep all three responses
SHOP = f"""<!doctype html><html><head><meta charset="utf-8"><title>Copy me</title>
<link rel="stylesheet" href="/app.css"><script src="/app.js"></script></head><body>
<h1>Hello</h1><p>Enough ordinary text so that the page is clearly not empty, for the copy to be meaningful.</p>
<img id="early" src="{GIF}" width="200" height="100"><input type="text" id="name"><div id="slot"></div>
</body></html>""".encode()
ROUTES = {
    '/': (200, {}, SHOP),
    '/app.css': (200, {'Content-Type': 'text/css'}, b'body { font-family: sans-serif; }'),
    '/app.js': (200, {'Content-Type': 'application/javascript'},
                b"fetch('/data.json').then(r => r.json()).then(d => { document.getElementById('slot').innerHTML = d.html })"),
    '/data.json': (200, {'Content-Type': 'application/json'}, json.dumps({'html': f'<img id="late" src="{GIF}" width="20" height="20">'}).encode()),
}


def har_urls(zip_path: Path) -> list[str]:
    with zipfile.ZipFile(zip_path) as z:
        har = json.loads(z.read('har.har'))
    return [e['request']['url'] for e in har['log']['entries']]


@override_settings(SCAN_ALLOW_PRIVATE_HOSTS=True)  # the test site lives on 127.0.0.1
class RecordingTests(RealBrowserMixin, SimpleTestCase):
    def test_no_copy_unless_asked_for(self):
        base, _ = serve(dict(ROUTES), self)
        self.assertIsNone(run_scan(base + '/', 'wcag_2_1_aa').snapshot)

    def test_the_copy_holds_everything_the_page_loaded(self):
        base, _ = serve(dict(ROUTES), self)
        result = run_scan(base + '/', 'wcag_2_1_aa', record_snapshot=True)
        self.addCleanup(result.discard)
        self.assertTrue(result.snapshot.is_file())
        self.assertTrue(zipfile.is_zipfile(result.snapshot))
        urls = har_urls(result.snapshot)
        for path in ['/', '/app.css', '/app.js', '/data.json']:
            self.assertIn(base + path, urls)
        # the scan itself saw the late image too (the copy and the scan describe the same page)
        self.assertEqual(sorted(n['target'][0] for v in result.raw['violations'] if v['id'] == 'image-alt' for n in v['nodes']), ['#early', '#late'])

    def test_discard_removes_the_temporary_copy(self):
        base, _ = serve(dict(ROUTES), self)
        result = run_scan(base + '/', 'wcag_2_1_aa', record_snapshot=True)
        folder = result.snapshot.parent
        result.discard()
        self.assertEqual((folder.exists(), result.snapshot), (False, None))
        result.discard()  # harmless a second time

    def temp_dirs(self):
        created, real = [], tempfile.mkdtemp

        def tracking(*args, **kwargs):
            created.append(real(*args, **kwargs))
            return created[-1]

        patcher = mock.patch.object(runner.tempfile, 'mkdtemp', side_effect=tracking)
        patcher.start()
        self.addCleanup(patcher.stop)
        return created

    def test_failed_scans_leave_no_temporary_files(self):
        created = self.temp_dirs()
        base, _ = serve({'/': (200, {}, b'<!doctype html><html><body></body></html>'), '/gone': (404, {}, b'x')}, self)
        for path in ['/', '/gone']:  # a blank page and an HTTP error
            with self.subTest(path=path), self.assertRaises(ScanFailed):
                run_scan(base + path, 'wcag_2_1_aa', record_snapshot=True)
        self.assertEqual(len(created), 2)
        self.assertFalse(any(Path(d).exists() for d in created))

    def test_a_copy_that_is_too_big_is_dropped_but_the_scan_succeeds(self):
        created = self.temp_dirs()
        base, _ = serve(dict(ROUTES), self)
        with mock.patch.object(runner, 'MAX_SNAPSHOT_BYTES', 10):
            result = run_scan(base + '/', 'wcag_2_1_aa', record_snapshot=True)
        self.assertIsNone(result.snapshot)
        self.assertIn('image-alt', {v['id'] for v in result.raw['violations']})
        self.assertFalse(any(Path(d).exists() for d in created))


def result_with_snapshot(content=b'PK-fake-har'):
    folder = Path(tempfile.mkdtemp(prefix='a11y-snapshot-test-'))
    (folder / 'snapshot.zip').write_bytes(content)
    return RunResult(raw=RAW, screenshot=PNG, page_height=2400, snapshot=folder / 'snapshot.zip')


class StoringTests(MediaMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.scan = make_scan(target_url='https://example.com/shop', status='running')

    def test_the_worker_asks_the_runner_for_a_copy(self):
        kwargs = []
        process(self.scan, run=fake_run(kwargs=kwargs))
        self.assertEqual(kwargs, [{'record_snapshot': True}])

    def test_the_copy_is_stored_with_the_scan(self):
        result = result_with_snapshot(b'PK-fake-har')
        temp_folder = result.snapshot.parent
        process(self.scan, run=fake_run(result=result))
        self.scan.refresh_from_db()
        self.assertEqual((self.scan.status, self.scan.snapshot_url), ('done', f'scans/{self.scan.pk}/snapshot.zip'))
        self.assertEqual((self.root / self.scan.snapshot_url).read_bytes(), b'PK-fake-har')
        self.assertFalse(temp_folder.exists())  # the temporary file is gone once it is stored

    def test_a_scan_without_a_copy_has_no_snapshot_url(self):
        process(self.scan, run=fake_run())
        self.scan.refresh_from_db()
        self.assertEqual((self.scan.status, self.scan.snapshot_url), ('done', None))

    def test_failing_to_store_the_copy_does_not_fail_the_scan(self):
        result = result_with_snapshot()
        with mock.patch.object(storage, 'save_snapshot', side_effect=OSError('disk full')), self.assertLogs('scans.services', level='ERROR'):
            process(self.scan, run=fake_run(result=result))
        self.scan.refresh_from_db()
        self.assertEqual((self.scan.status, self.scan.snapshot_url), ('done', None))
        self.assertFalse(result.snapshot is not None and result.snapshot.exists())

    def test_a_failed_save_removes_the_stored_copy_too(self):
        result = result_with_snapshot()
        temp_folder = result.snapshot.parent
        with mock.patch('scans.services.IssueElement.objects.bulk_create', side_effect=RuntimeError('boom')), self.assertLogs('scans.services', level='ERROR'):
            process(self.scan, run=fake_run(result=result))
        self.scan.refresh_from_db()
        self.assertEqual((self.scan.status, self.scan.snapshot_url), ('failed', None))
        self.assertFalse((self.root / 'scans' / str(self.scan.pk) / 'snapshot.zip').exists())
        self.assertFalse(temp_folder.exists())
        self.assertEqual(Issue.objects.count(), 0)

    def test_the_temporary_copy_is_removed_when_the_runner_succeeds_but_the_scan_cannot_finish(self):
        result = result_with_snapshot()
        temp_folder = result.snapshot.parent
        Scan.objects.filter(pk=self.scan.pk).update(status='done')  # finished by someone else meanwhile
        process(self.scan, run=fake_run(result=result))
        self.assertFalse(temp_folder.exists())

    def test_the_api_does_not_expose_the_copy(self):
        from projects.testing import api_client

        process(self.scan, run=fake_run(result=result_with_snapshot()))
        data = api_client(self.scan.scanned_by).get(f'/api/scans/{self.scan.pk}/').data
        self.assertNotIn('snapshot_url', data)


@override_settings(SCAN_ALLOW_PRIVATE_HOSTS=True)
class WorkerRecordsACopyTests(RealBrowserMixin, MediaMixin, TestCase):
    def test_a_queued_scan_ends_up_with_a_real_copy(self):
        base, _ = serve(dict(ROUTES), self)
        scan = make_scan(target_url=base + '/')
        call_command('run_scan_worker', '--once', stdout=io.StringIO())
        scan.refresh_from_db()
        self.assertEqual(scan.status, 'done')
        stored = storage.resolve(scan.snapshot_url)
        self.assertTrue(zipfile.is_zipfile(stored))
        self.assertIn(base + '/data.json', har_urls(stored))
        self.assertEqual(sorted(p.name for p in stored.parent.iterdir()), ['screenshot.png', 'snapshot.zip'])  # no leftovers
