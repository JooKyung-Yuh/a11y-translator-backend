from django.test import TestCase

from .models import Task, TaskAssignment, TaskTransferRequest
from .serializers import TRANSFER_FIELDS
from .testing import api_client, join, make_owned_project, make_project, make_task, make_user


class TransferSetup:
    def setUp(self):
        self.project, self.owner = make_owned_project()
        team = self.project.team
        self.admin, self.a, self.b, self.c = make_user('admin'), make_user('a'), make_user('b'), make_user('c')
        join(team, self.admin, 'pm', permission_role='admin')
        for u in (self.a, self.b, self.c):
            join(team, u, 'designer')
        self.task = make_task(self.project, assignee=self.a)
        self.b_task = make_task(self.project, assignee=self.b)

    def logs(self, task):
        return list(TaskAssignment.objects.filter(task=task).order_by('assignment_id')
                    .values_list('method', 'from_user_id', 'to_user_id', 'assigned_by_id'))


class AssignTests(TransferSetup, TestCase):
    """K4  POST /api/tasks/<task_id>/assign/"""

    def assign(self, user, assignee_id):
        return api_client(user).post(f'/api/tasks/{self.task.pk}/assign/', {'assignee_id': assignee_id}, format='json')

    def test_owner_or_admin_reassigns_and_it_is_logged(self):
        res = self.assign(self.owner, self.b.pk)
        self.assertEqual((res.status_code, res.data['assignee_id']), (200, self.b.pk))
        self.assertEqual(self.assign(self.admin, self.c.pk).data['assignee_id'], self.c.pk)
        self.assertEqual(self.logs(self.task), [('manual', self.a.pk, self.b.pk, self.owner.pk), ('manual', self.b.pk, self.c.pk, self.admin.pk)])

    def test_unassign(self):
        self.assertIsNone(self.assign(self.owner, None).data['assignee_id'])
        self.assertEqual(self.logs(self.task), [('manual', self.a.pk, None, self.owner.pk)])

    def test_same_assignee_logs_nothing(self):
        self.assertEqual(self.assign(self.owner, self.a.pk).status_code, 200)
        self.assertEqual(self.logs(self.task), [])

    def test_members_cannot_reassign(self):
        self.assertEqual(self.assign(self.a, self.b.pk).status_code, 403)
        self.assertEqual(self.assign(make_user(), self.b.pk).status_code, 403)

    def test_only_to_team_members(self):
        self.assertEqual(self.assign(self.owner, make_user().pk).status_code, 400)

    def test_reassigning_cancels_pending_requests(self):
        req = TaskTransferRequest.objects.create(task=self.task, requester=self.a, target_user=self.b)
        self.assign(self.owner, self.c.pk)
        req.refresh_from_db()
        self.assertEqual(req.status, 'cancelled')
        self.assertIsNotNone(req.responded_at)


class TransferRequestTests(TransferSetup, TestCase):
    """K5  POST /api/tasks/<task_id>/transfer-requests/"""

    def ask(self, data, user=None, task=None):
        task = task or self.task
        return api_client(user or self.a).post(f'/api/tasks/{task.pk}/transfer-requests/', data, format='json')

    def test_ask_a_teammate_to_take_it(self):
        res = self.ask({'target_user_id': self.b.pk, 'message': '이번 주에 바빠서요'})
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(sorted(res.data), sorted(TRANSFER_FIELDS))
        self.assertEqual((res.data['status'], res.data['requester_id'], res.data['target_user_id'], res.data['swap_task_id']),
                         ('pending', self.a.pk, self.b.pk, None))

    def test_ask_to_swap(self):
        res = self.ask({'target_user_id': self.b.pk, 'swap_task_id': self.b_task.pk})
        self.assertEqual((res.status_code, res.data['swap_task_id']), (201, self.b_task.pk))

    def test_only_the_assignee_can_ask(self):
        self.assertEqual(self.ask({'target_user_id': self.c.pk}, user=self.b).status_code, 403)

    def test_bad_targets(self):
        self.assertEqual(self.ask({'target_user_id': self.a.pk}).status_code, 400)  # myself
        self.assertEqual(self.ask({'target_user_id': make_user().pk}).status_code, 400)  # not in the team
        self.assertEqual(self.ask({}).status_code, 400)

    def test_bad_swap_tasks(self):
        c_task = make_task(self.project, assignee=self.c)
        self.assertEqual(self.ask({'target_user_id': self.b.pk, 'swap_task_id': c_task.pk}).status_code, 400)  # not b's
        elsewhere = make_task(make_project(), assignee=self.b)
        self.assertEqual(self.ask({'target_user_id': self.b.pk, 'swap_task_id': elsewhere.pk}).status_code, 400)  # other team
        self.assertEqual(self.ask({'target_user_id': self.b.pk, 'swap_task_id': self.task.pk}).status_code, 400)  # itself

    def test_one_pending_request_per_task(self):
        self.ask({'target_user_id': self.b.pk})
        self.assertEqual(self.ask({'target_user_id': self.c.pk}).status_code, 409)

    def test_done_tasks_are_not_handed_over(self):
        Task.objects.filter(pk=self.task.pk).update(status='done')
        self.assertEqual(self.ask({'target_user_id': self.b.pk}).status_code, 400)


class RespondTests(TransferSetup, TestCase):
    """K6  POST /api/transfer-requests/<request_id>/accept/ | reject/"""

    def request(self, swap=False):
        return TaskTransferRequest.objects.create(task=self.task, requester=self.a, target_user=self.b,
                                                  swap_task=self.b_task if swap else None)

    def answer(self, req, action, user=None):
        return api_client(user or self.b).post(f'/api/transfer-requests/{req.pk}/{action}/')

    def test_accept_a_handover(self):
        req = self.request()
        res = self.answer(req, 'accept')
        self.assertEqual((res.status_code, res.data['status']), (200, 'accepted'))
        self.assertIsNotNone(res.data['responded_at'])
        self.task.refresh_from_db()
        self.assertEqual(self.task.assignee_id, self.b.pk)
        self.assertEqual(self.logs(self.task), [('transfer', self.a.pk, self.b.pk, self.b.pk)])

    def test_accept_a_swap(self):
        req = self.request(swap=True)
        self.assertEqual(self.answer(req, 'accept').status_code, 200)
        self.task.refresh_from_db()
        self.b_task.refresh_from_db()
        self.assertEqual((self.task.assignee_id, self.b_task.assignee_id), (self.b.pk, self.a.pk))
        self.assertEqual(self.logs(self.b_task), [('swap', self.b.pk, self.a.pk, self.b.pk)])

    def test_reject(self):
        req = self.request()
        self.assertEqual(self.answer(req, 'reject').data['status'], 'rejected')
        self.task.refresh_from_db()
        self.assertEqual(self.task.assignee_id, self.a.pk)

    def test_only_the_target_answers(self):
        req = self.request()
        self.assertEqual(self.answer(req, 'accept', user=self.a).status_code, 403)
        self.assertEqual(self.answer(req, 'accept', user=self.owner).status_code, 403)

    def test_answer_once(self):
        req = self.request()
        self.answer(req, 'reject')
        self.assertEqual(self.answer(req, 'accept').status_code, 409)

    def test_stale_request_is_cancelled(self):
        req = self.request(swap=True)
        Task.objects.filter(pk=self.b_task.pk).update(assignee=self.c)  # b no longer holds the swap task
        self.assertEqual(self.answer(req, 'accept').status_code, 409)
        req.refresh_from_db()
        self.assertEqual(req.status, 'cancelled')
        self.task.refresh_from_db()
        self.assertEqual(self.task.assignee_id, self.a.pk)

    def test_accepting_cancels_other_requests_on_the_same_tasks(self):
        req = self.request(swap=True)
        other = TaskTransferRequest.objects.create(task=self.b_task, requester=self.b, target_user=self.c)
        self.answer(req, 'accept')
        other.refresh_from_db()
        self.assertEqual(other.status, 'cancelled')

    def test_missing_request_is_404(self):
        self.assertEqual(api_client(self.b).post('/api/transfer-requests/999999/accept/').status_code, 404)
