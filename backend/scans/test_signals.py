from django.test import TestCase

from .models import Scan
from .services import complete_scan
from .signals import scan_completed
from .tests import make_scan


class ScanCompletedTests(TestCase):
    def setUp(self):
        self.received = []
        self.handler = lambda sender, scan, **kw: self.received.append((sender, scan.pk, scan.status))
        scan_completed.connect(self.handler)
        self.addCleanup(scan_completed.disconnect, self.handler)

    def test_sent_once_after_commit_with_scan(self):
        scan = make_scan(status='running')
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            self.assertTrue(complete_scan(scan))
        self.assertEqual(self.received, [])  # nothing before the transaction commits
        for cb in callbacks:
            cb()
        self.assertEqual(self.received, [(Scan, scan.pk, 'done')])
        scan.refresh_from_db()
        self.assertEqual(scan.status, 'done')

    def test_queued_scan_can_complete(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.assertTrue(complete_scan(make_scan()))
        self.assertEqual(len(self.received), 1)

    def test_not_sent_twice(self):
        scan = make_scan(status='running')
        with self.captureOnCommitCallbacks(execute=True):
            self.assertTrue(complete_scan(scan))
            self.assertFalse(complete_scan(scan))
        self.assertEqual(len(self.received), 1)

    def test_failed_scan_cannot_complete(self):
        scan = make_scan(status='failed', error_message='x')
        with self.captureOnCommitCallbacks(execute=True):
            self.assertFalse(complete_scan(scan))
        self.assertEqual(self.received, [])
        scan.refresh_from_db()
        self.assertEqual((scan.status, scan.error_message), ('failed', 'x'))

    def test_clears_error_message(self):
        scan = make_scan(status='running', error_message='old')
        complete_scan(scan)
        scan.refresh_from_db()
        self.assertIsNone(scan.error_message)

    def test_a_broken_receiver_does_not_stop_the_others(self):
        def broken(sender, scan, **kw):
            raise RuntimeError('boom')

        scan_completed.connect(broken)
        self.addCleanup(scan_completed.disconnect, broken)
        with self.assertLogs('scans.services', level='ERROR'), self.captureOnCommitCallbacks(execute=True):
            self.assertTrue(complete_scan(make_scan(status='running')))
        self.assertEqual(len(self.received), 1)
