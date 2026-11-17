from django.test import TestCase

from scans.fingerprint import fingerprint
from scans.services import complete_scan

from .models import RoleRule, Task, TaskAssignment
from .services import TaskError, generate_tasks
from .testing import api_client, filed_scan, join, make_issue, make_owned_project, make_project, make_scan, make_task, make_user

PAGE = 'https://example.com/page'


def issue(scan, no, rule_id, category, severity='serious'):
    return make_issue(scan, no, rule_id=rule_id, category=category, severity=severity, fingerprint=fingerprint(rule_id, PAGE))


class GenerateTasksTests(TestCase):
    def setUp(self):
        self.project, self.owner = make_owned_project()
        team = self.project.team
        self.d1, self.d2, self.dev = make_user('d1'), make_user('d2'), make_user('dev')
        join(team, self.d1, 'designer', days_ago=10)
        join(team, self.d2, 'designer', days_ago=5)
        join(team, self.dev, 'developer', days_ago=7)
        self.scan = filed_scan(self.project, page_url=PAGE)

    def test_one_task_per_issue_with_issue_fields(self):
        i = issue(self.scan, 1, 'image-alt', 'alt_text', severity='critical')
        created, existing = generate_tasks(self.scan)
        self.assertEqual((len(created), existing), (1, []))
        t = created[0]
        self.assertEqual((t.project_id, t.source_issue_id, t.issue_fingerprint, t.title, t.description),
                         (self.project.pk, i.pk, i.fingerprint, i.title, i.description))
        self.assertEqual((t.status, t.priority, t.work_role, t.created_by_id), ('todo', 'high', 'developer', None))

    def test_auto_assign_by_role_spreads_the_load(self):
        issue(self.scan, 1, 'color-contrast', 'color_contrast')
        issue(self.scan, 2, 'link-in-text-block', 'color_contrast')
        issue(self.scan, 3, 'image-alt', 'alt_text')
        created, _ = generate_tasks(self.scan)
        # d1 joined first -> first contrast task; d2 then has fewer open tasks -> second one
        self.assertEqual([t.assignee_id for t in created], [self.d1.pk, self.d2.pk, self.dev.pk])

    def test_every_auto_assignment_is_logged(self):
        issue(self.scan, 1, 'image-alt', 'alt_text')
        task = generate_tasks(self.scan)[0][0]
        log = TaskAssignment.objects.get(task=task)
        self.assertEqual((log.method, log.from_user_id, log.to_user_id, log.assigned_by_id), ('auto', None, self.dev.pk, None))

    def test_no_member_with_the_role_leaves_the_task_unassigned(self):
        issue(self.scan, 1, 'html-has-lang', 'other')  # role_rules: other -> pm, nobody is pm here
        task = generate_tasks(self.scan)[0][0]
        self.assertEqual((task.work_role, task.assignee_id), ('pm', None))
        self.assertFalse(TaskAssignment.objects.exists())

    def test_category_without_a_rule_uses_the_other_rule(self):
        RoleRule.objects.filter(category='keyboard').delete()
        issue(self.scan, 1, 'tabindex', 'keyboard')
        self.assertEqual(generate_tasks(self.scan)[0][0].work_role, 'pm')

    def test_only_open_tasks_in_the_same_team_count(self):
        # d1 (earliest) has 1 open task here and closed / other-team tasks that must not count; d2 has 0 -> d2
        make_task(self.project, assignee=self.d1, status='in_progress')
        make_task(self.project, assignee=self.d1, status='done')
        make_task(self.project, assignee=self.d1, status='in_review')
        other_team_project = make_project()
        make_task(other_team_project, assignee=self.d2, status='todo')
        issue(self.scan, 1, 'color-contrast', 'color_contrast')
        self.assertEqual(generate_tasks(self.scan)[0][0].assignee_id, self.d2.pk)

    def test_open_tasks_in_another_project_of_the_team_count(self):
        sibling = make_project(team=self.project.team)
        make_task(sibling, assignee=self.d1, status='todo')
        issue(self.scan, 1, 'color-contrast', 'color_contrast')
        self.assertEqual(generate_tasks(self.scan)[0][0].assignee_id, self.d2.pk)

    def test_second_call_creates_nothing(self):
        issue(self.scan, 1, 'image-alt', 'alt_text')
        first, _ = generate_tasks(self.scan)
        created, existing = generate_tasks(self.scan)
        self.assertEqual((created, [t.pk for t in existing]), ([], [first[0].pk]))
        self.assertEqual(Task.objects.count(), 1)

    def test_issue_without_fingerprint_still_gets_a_task(self):
        make_issue(self.scan, 1, fingerprint=None)
        self.assertIsNone(generate_tasks(self.scan)[0][0].issue_fingerprint)

    def test_unfiled_or_unfinished_scans_are_refused(self):
        with self.assertRaises(TaskError):
            generate_tasks(make_scan(self.owner, status='done'))
        with self.assertRaises(TaskError):
            generate_tasks(filed_scan(self.project, status='running', page_url='https://example.com/other'))


class ScanCompletedReceiverTests(TestCase):
    def setUp(self):
        self.project, self.owner = make_owned_project()

    def test_filed_scan_gets_tasks_when_done(self):
        scan = filed_scan(self.project, status='running', page_url=PAGE)
        issue(scan, 1, 'image-alt', 'alt_text')
        with self.captureOnCommitCallbacks(execute=True):
            complete_scan(scan)
        self.assertEqual(Task.objects.filter(project=self.project).count(), 1)

    def test_unfiled_scan_gets_none(self):
        scan = make_scan(self.owner, status='running')
        make_issue(scan, 1)
        with self.captureOnCommitCallbacks(execute=True):
            complete_scan(scan)
        self.assertFalse(Task.objects.exists())


class ScanTasksApiTests(TestCase):
    """K2  POST /api/scans/<scan_id>/tasks/"""

    def setUp(self):
        self.project, self.owner = make_owned_project()
        self.scan = filed_scan(self.project, page_url=PAGE)
        issue(self.scan, 1, 'image-alt', 'alt_text')
        self.url = f'/api/scans/{self.scan.pk}/tasks/'

    def test_creates_then_reports_existing(self):
        res = api_client(self.owner).post(self.url)
        self.assertEqual(res.status_code, 201)
        self.assertEqual((len(res.data['created']), res.data['existing']), (1, []))
        self.assertEqual(res.data['created'][0]['title'], 't')
        res = api_client(self.owner).post(self.url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual((res.data['created'], len(res.data['existing'])), ([], 1))

    def test_unfiled_scan_is_a_400(self):
        scan = make_scan(self.owner, status='done')
        res = api_client(self.owner).post(f'/api/scans/{scan.pk}/tasks/')
        self.assertEqual(res.status_code, 400)

    def test_outsider_gets_403(self):
        self.assertEqual(api_client(make_user()).post(self.url).status_code, 403)
