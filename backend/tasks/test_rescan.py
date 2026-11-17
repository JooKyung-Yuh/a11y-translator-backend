from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from scans.fingerprint import fingerprint
from scans.models import Scan
from scans.services import complete_scan, file_scan

from .models import Task
from .services import generate_tasks
from .testing import api_client, filed_scan, join, make_issue, make_owned_project, make_scan, make_user, make_version

PAGE = 'https://example.com/page'


def found(scan, rule_id='image-alt', page=PAGE, no=1):
    return make_issue(scan, no, rule_id=rule_id, fingerprint=fingerprint(rule_id, page))


class RescanTests(TestCase):
    """C-10: the same problem (rule + page) in a later scan attaches to the task made the first time."""

    def setUp(self):
        self.project, self.owner = make_owned_project()
        join(self.project.team, make_user('dev'), 'developer')
        self.v1 = filed_scan(self.project, page_url=PAGE)
        found(self.v1)
        self.task = generate_tasks(self.v1)[0][0]

    def next_scan(self, page=PAGE, **kw):
        return filed_scan(self.project, page_url=page, version=make_version(self.project), **kw)

    def test_same_problem_in_the_next_version_reuses_the_task(self):
        v2 = self.next_scan()
        found(v2)
        created, existing = generate_tasks(v2)
        self.assertEqual((created, [t.pk for t in existing]), ([], [self.task.pk]))
        self.assertEqual(Task.objects.count(), 1)

    def test_same_rule_on_another_page_is_another_task(self):
        other = 'https://example.com/other'
        scan = self.next_scan(page=other)
        found(scan, page=other)
        self.assertEqual(len(generate_tasks(scan)[0]), 1)

    def test_done_task_found_again_is_reopened(self):
        Task.objects.filter(pk=self.task.pk).update(status='done', completed_at=timezone.now() - timedelta(hours=1))
        v2 = self.next_scan()
        found(v2)
        generate_tasks(v2)
        self.task.refresh_from_db()
        self.assertEqual((self.task.status, self.task.completed_at), ('todo', None))

    def test_older_scan_does_not_reopen(self):
        Task.objects.filter(pk=self.task.pk).update(status='done', completed_at=timezone.now())
        Scan.objects.filter(pk=self.v1.pk).update(scanned_at=timezone.now() - timedelta(days=1))
        self.v1.refresh_from_db()
        generate_tasks(self.v1)  # K2 again on the old scan
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, 'done')

    def test_finished_rescan_attaches_through_the_signal(self):
        v2 = self.next_scan(status='running')
        found(v2)
        with self.captureOnCommitCallbacks(execute=True):
            complete_scan(v2)
        self.assertEqual(Task.objects.count(), 1)

    def test_unfiled_rescan_attaches_after_filing(self):
        again = make_scan(self.owner, status='done', target_url=PAGE)  # e.g. B-11 rescan_from_snapshot: unfiled
        found(again)
        self.assertTrue(file_scan(again, make_version(self.project), self.v1.page))
        self.assertEqual(generate_tasks(again)[1][0].pk, self.task.pk)

    def test_issue_detail_of_the_rescan_shows_the_same_task(self):
        v2 = self.next_scan()
        issue = found(v2)
        generate_tasks(v2)
        res = api_client(self.owner).get(f'/api/scans/{v2.pk}/issues/{issue.pk}/')  # B's S4
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['task']['task_id'], self.task.pk)
