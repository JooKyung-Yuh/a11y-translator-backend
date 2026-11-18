from django.db import IntegrityError, transaction
from django.test import TestCase

from .models import RoleRule, Task, TaskAssignment, TaskTransferRequest
from .testing import make_issue, make_project, make_scan, make_task, make_user


class RoleRuleSeedTests(TestCase):
    def test_migration_seeds_the_five_schema_rows(self):
        self.assertEqual(dict(RoleRule.objects.values_list('category', 'work_role')), {
            'color_contrast': 'designer',
            'alt_text': 'developer',
            'keyboard': 'developer',
            'form_label': 'developer',
            'other': 'pm',
        })


class TaskModelTests(TestCase):
    def setUp(self):
        self.project = make_project()

    def test_defaults(self):
        task = make_task(self.project)
        self.assertEqual((task.status, task.priority), ('todo', 'normal'))
        self.assertIsNone(task.assignee_id)
        self.assertIsNone(task.completed_at)

    def test_one_task_per_fingerprint_in_a_project(self):
        make_task(self.project, issue_fingerprint='f' * 64)
        make_task(make_project(), issue_fingerprint='f' * 64)  # other project: fine
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_task(self.project, issue_fingerprint='f' * 64)

    def test_manual_tasks_without_fingerprint_do_not_collide(self):
        make_task(self.project)
        make_task(self.project)
        self.assertEqual(Task.objects.filter(issue_fingerprint__isnull=True).count(), 2)

    def test_status_and_priority_checks(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_task(self.project, status='later')
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_task(self.project, priority='urgent')

    def test_deleting_the_source_issue_keeps_the_task(self):
        issue = make_issue(make_scan())
        task = make_task(self.project, source_issue=issue)
        issue.scan.delete()
        task.refresh_from_db()
        self.assertIsNone(task.source_issue_id)

    def test_deleting_the_assignee_unassigns(self):
        user = make_user()
        task = make_task(self.project, assignee=user)
        user.delete()
        task.refresh_from_db()
        self.assertIsNone(task.assignee_id)

    def test_deleting_the_project_deletes_tasks_and_history(self):
        task = make_task(self.project)
        TaskAssignment.objects.create(task=task, method='auto')
        self.project.delete()
        self.assertEqual(Task.objects.count() + TaskAssignment.objects.count(), 0)

    def test_assignment_method_check(self):
        task = make_task(self.project)
        with self.assertRaises(IntegrityError), transaction.atomic():
            TaskAssignment.objects.create(task=task, method='magic')

    def test_transfer_request_status_check_and_default(self):
        task = make_task(self.project)
        a, b = make_user(), make_user()
        req = TaskTransferRequest.objects.create(task=task, requester=a, target_user=b)
        self.assertEqual(req.status, 'pending')
        with self.assertRaises(IntegrityError), transaction.atomic():
            TaskTransferRequest.objects.create(task=task, requester=a, target_user=b, status='maybe')
