from unittest import mock

from django.test import TestCase

from scans.fingerprint import fingerprint

from .models import TaskTransferRequest
from .services import generate_tasks
from .testing import api_client, filed_scan, join, make_issue, make_owned_project, make_task, make_user


def calls(notify):
    """[(user_id, type, actor_id, {target: id})] from the mocked notify()."""
    out = []
    for c in notify.call_args_list:
        user, type_ = c.args
        actor = c.kwargs.pop('actor', None)
        out.append((user.pk, type_, actor.pk if actor else None, {k: v.pk for k, v in c.kwargs.items()}))
    return out


@mock.patch('notifications.services.notify')
class TaskNotificationTests(TestCase):
    def setUp(self):
        self.project, self.owner = make_owned_project()
        self.a, self.b = make_user('a'), make_user('b')
        join(self.project.team, self.a, 'developer')
        join(self.project.team, self.b, 'developer')

    def test_auto_assignment_notifies_the_assignee(self, notify):
        scan = filed_scan(self.project)
        make_issue(scan, 1, fingerprint=fingerprint('image-alt', scan.target_url))
        with self.captureOnCommitCallbacks(execute=True):
            task = generate_tasks(scan)[0][0]
        self.assertEqual(calls(notify), [(task.assignee_id, 'assigned', None, {'task': task.pk})])

    def test_direct_assignment_notifies_the_new_assignee_only(self, notify):
        task = make_task(self.project, assignee=self.a)
        with self.captureOnCommitCallbacks(execute=True):
            api_client(self.owner).post(f'/api/tasks/{task.pk}/assign/', {'assignee_id': self.b.pk}, format='json')
            api_client(self.owner).post(f'/api/tasks/{task.pk}/assign/', {'assignee_id': None}, format='json')
        self.assertEqual(calls(notify), [(self.b.pk, 'assigned', self.owner.pk, {'task': task.pk})])

    def test_transfer_request_notifies_the_target(self, notify):
        task = make_task(self.project, assignee=self.a)
        with self.captureOnCommitCallbacks(execute=True):
            res = api_client(self.a).post(f'/api/tasks/{task.pk}/transfer-requests/', {'target_user_id': self.b.pk}, format='json')
        self.assertEqual(calls(notify), [(self.b.pk, 'transfer_request', self.a.pk, {'request': res.data['request_id']})])

    def test_accepted_swap_notifies_the_requester_about_the_task_received(self, notify):
        mine, theirs = make_task(self.project, assignee=self.a), make_task(self.project, assignee=self.b)
        req = TaskTransferRequest.objects.create(task=mine, swap_task=theirs, requester=self.a, target_user=self.b)
        with self.captureOnCommitCallbacks(execute=True):
            api_client(self.b).post(f'/api/transfer-requests/{req.pk}/accept/')
        # b took `mine` by accepting (no self-notification); a received `theirs`
        self.assertEqual(calls(notify), [(self.a.pk, 'assigned', self.b.pk, {'task': theirs.pk})])

    def test_nothing_before_commit_and_a_broken_notify_keeps_the_change(self, notify):
        notify.side_effect = RuntimeError('boom')
        task = make_task(self.project, assignee=self.a)
        with self.assertLogs('tasks.notify', level='ERROR'), self.captureOnCommitCallbacks(execute=True):
            res = api_client(self.owner).post(f'/api/tasks/{task.pk}/assign/', {'assignee_id': self.b.pk}, format='json')
            notify.assert_not_called()  # still inside the transaction
        self.assertEqual(res.status_code, 200)
        task.refresh_from_db()
        self.assertEqual(task.assignee_id, self.b.pk)
