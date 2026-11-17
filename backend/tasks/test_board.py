from django.test import TestCase

from .serializers import TASK_FIELDS
from .testing import api_client, join, make_owned_project, make_project, make_task, make_user


class ProjectTasksTests(TestCase):
    """K1  GET /api/projects/<project_id>/tasks/"""

    def setUp(self):
        self.project, self.owner = make_owned_project()
        self.dev = make_user('dev')
        join(self.project.team, self.dev, 'developer')
        self.a = make_task(self.project, assignee=self.dev, work_role='developer', status='in_progress')
        self.b = make_task(self.project, work_role='designer')
        make_task(make_project())  # another project's task never shows
        self.url = f'/api/projects/{self.project.pk}/tasks/'
        self.client_ = api_client(self.dev)

    def ids(self, query=''):
        res = self.client_.get(self.url + query)
        self.assertEqual(res.status_code, 200, res.data)
        return [t['task_id'] for t in res.data]

    def test_lists_the_project_tasks_with_all_fields(self):
        res = self.client_.get(self.url)
        self.assertEqual([t['task_id'] for t in res.data], [self.a.pk, self.b.pk])
        self.assertEqual(sorted(res.data[0]), sorted(TASK_FIELDS))

    def test_filters(self):
        self.assertEqual(self.ids('?status=in_progress'), [self.a.pk])
        self.assertEqual(self.ids(f'?assignee_id={self.dev.pk}'), [self.a.pk])
        self.assertEqual(self.ids('?assignee_id=none'), [self.b.pk])
        self.assertEqual(self.ids('?work_role=designer'), [self.b.pk])

    def test_bad_filter_values_are_400(self):
        self.assertEqual(self.client_.get(self.url + '?status=later').status_code, 400)
        self.assertEqual(self.client_.get(self.url + '?assignee_id=me').status_code, 400)

    def test_outsider_and_missing_project(self):
        self.assertEqual(api_client(make_user()).get(self.url).status_code, 403)
        self.assertEqual(self.client_.get('/api/projects/999999/tasks/').status_code, 404)


class TaskUpdateTests(TestCase):
    """K3  PATCH /api/tasks/<task_id>/"""

    def setUp(self):
        self.project, self.owner = make_owned_project()
        self.task = make_task(self.project)
        self.url = f'/api/tasks/{self.task.pk}/'
        self.client_ = api_client(self.owner)

    def patch(self, data):
        return self.client_.patch(self.url, data, format='json')

    def test_done_sets_completed_at_and_leaving_done_clears_it(self):
        res = self.patch({'status': 'done'})
        self.assertEqual(res.status_code, 200)
        self.assertIsNotNone(res.data['completed_at'])
        first = res.data['completed_at']
        self.assertEqual(self.patch({'status': 'done'}).data['completed_at'], first)  # stays the first completion time
        self.assertIsNone(self.patch({'status': 'in_review'}).data['completed_at'])

    def test_priority_and_due_date(self):
        res = self.patch({'priority': 'high', 'due_date': '2026-12-01'})
        self.assertEqual((res.data['priority'], res.data['due_date']), ('high', '2026-12-01'))
        self.assertIsNone(self.patch({'due_date': None}).data['due_date'])

    def test_invalid_values_are_400(self):
        self.assertEqual(self.patch({'status': 'later'}).status_code, 400)
        self.assertEqual(self.patch({}).status_code, 400)
        res = self.patch({'assignee_id': 3})
        self.assertEqual(res.status_code, 400)
        self.task.refresh_from_db()
        self.assertIsNone(self.task.assignee_id)

    def test_get_one_task(self):
        res = self.client_.get(self.url)
        self.assertEqual((res.status_code, res.data['task_id']), (200, self.task.pk))

    def test_outsider_and_missing_task(self):
        self.assertEqual(api_client(make_user()).patch(self.url, {'status': 'done'}, format='json').status_code, 403)
        self.assertEqual(self.client_.get('/api/tasks/999999/').status_code, 404)
