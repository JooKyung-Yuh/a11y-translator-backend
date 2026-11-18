from django.test import TestCase

from tasks.testing import api_client, filed_scan, join, make_issue, make_owned_project, make_project, make_scan, make_task, make_user

from .models import Comment, CommentMention
from .serializers import COMMENT_FIELDS


class CommentSetup:
    def setUp(self):
        self.project, self.owner = make_owned_project()
        team = self.project.team
        self.minjun, self.minjunho, self.seoyeon = make_user('민준'), make_user('민준호'), make_user('서연')
        for u in (self.minjun, self.minjunho, self.seoyeon):
            join(team, u, 'designer')
        self.scan = filed_scan(self.project)
        self.scan.page_height = 2000
        self.scan.save()
        self.issue = make_issue(self.scan, 1)
        self.task = make_task(self.project)
        self.url = f'/api/scans/{self.scan.pk}/comments/'
        self.client_ = api_client(self.minjun)

    def post(self, data, client=None):
        return (client or self.client_).post(self.url, data, format='json')


class CreateCommentTests(CommentSetup, TestCase):
    """C2  POST /api/scans/<scan_id>/comments/"""

    def test_free_pin(self):
        res = self.post({'body': '여기 글자가 흐려요', 'pin_x': 100, 'pin_y': 1500})
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(sorted(res.data), sorted(COMMENT_FIELDS))
        self.assertEqual((res.data['pin_x'], res.data['pin_y'], res.data['author_id'], res.data['author_name']),
                         (100, 1500, self.minjun.pk, '민준'))
        self.assertEqual((res.data['resolved'], res.data['parent_comment_id'], res.data['mentions']), (False, None, []))

    def test_pin_rules(self):
        self.assertEqual(self.post({'body': 'x', 'pin_x': 100}).status_code, 400)  # both or neither
        self.assertEqual(self.post({'body': 'x', 'pin_x': 1441, 'pin_y': 10}).status_code, 400)  # wider than the viewport
        self.assertEqual(self.post({'body': 'x', 'pin_x': 10, 'pin_y': 2001}).status_code, 400)  # below the page
        self.assertEqual(self.post({'body': 'x', 'pin_x': -1, 'pin_y': 10}).status_code, 400)

    def test_on_issue_and_task_of_this_scan_only(self):
        res = self.post({'body': 'x', 'issue_id': self.issue.pk, 'task_id': self.task.pk})
        self.assertEqual((res.status_code, res.data['issue_id'], res.data['task_id']), (201, self.issue.pk, self.task.pk))
        other_issue = make_issue(make_scan(), 1)
        self.assertIn('issue_id', self.post({'body': 'x', 'issue_id': other_issue.pk}).data)
        other_task = make_task(make_project())
        self.assertIn('task_id', self.post({'body': 'x', 'task_id': other_task.pk}).data)

    def test_unfiled_scan_has_no_tasks(self):
        scan = make_scan(self.owner, status='done')
        res = api_client(self.owner).post(f'/api/scans/{scan.pk}/comments/', {'body': 'x', 'task_id': self.task.pk}, format='json')
        self.assertEqual(res.status_code, 400)

    def test_reply_joins_the_thread(self):
        root = self.post({'body': 'root', 'issue_id': self.issue.pk, 'pin_x': 1, 'pin_y': 1}).data
        reply = self.post({'body': 'reply', 'parent_comment_id': root['comment_id']}).data
        self.assertEqual((reply['parent_comment_id'], reply['issue_id'], reply['pin_x']), (root['comment_id'], self.issue.pk, None))
        again = self.post({'body': 'reply to reply', 'parent_comment_id': reply['comment_id']}).data
        self.assertEqual(again['parent_comment_id'], root['comment_id'])

    def test_reply_rules(self):
        root = self.post({'body': 'root'}).data
        self.assertEqual(self.post({'body': 'x', 'parent_comment_id': root['comment_id'], 'pin_x': 1, 'pin_y': 1}).status_code, 400)
        self.assertEqual(self.post({'body': 'x', 'parent_comment_id': root['comment_id'], 'issue_id': self.issue.pk}).status_code, 400)
        elsewhere = Comment.objects.create(scan=make_scan(), author=self.owner, body='x')
        self.assertIn('parent_comment_id', self.post({'body': 'x', 'parent_comment_id': elsewhere.pk}).data)

    def test_body_is_required(self):
        self.assertEqual(self.post({'body': '   '}).status_code, 400)
        self.assertEqual(self.post({}).status_code, 400)

    def test_mentions_are_saved(self):
        res = self.post({'body': '@민준호 님, @서연 확인해 주세요'})
        self.assertEqual(res.data['mentions'], sorted([self.minjunho.pk, self.seoyeon.pk]))
        self.assertEqual(CommentMention.objects.filter(comment_id=res.data['comment_id']).count(), 2)

    def test_only_people_of_the_project_can_be_mentioned(self):
        make_user('지수')  # not in the team
        self.assertEqual(self.post({'body': '@지수 봐 주세요'}).data['mentions'], [])

    def test_on_an_unfiled_scan_only_its_owner_is_mentionable(self):
        scan = make_scan(self.minjun, status='done')
        res = self.client_.post(f'/api/scans/{scan.pk}/comments/', {'body': '@민준 메모, @서연'}, format='json')
        self.assertEqual(res.data['mentions'], [self.minjun.pk])

    def test_outsider_gets_403(self):
        self.assertEqual(self.post({'body': 'x'}, client=api_client(make_user())).status_code, 403)


class ListCommentsTests(CommentSetup, TestCase):
    """C1  GET /api/scans/<scan_id>/comments/"""

    def setUp(self):
        super().setUp()
        self.on_issue = self.post({'body': 'a', 'issue_id': self.issue.pk}).data['comment_id']
        self.on_task = self.post({'body': 'b', 'task_id': self.task.pk}).data['comment_id']
        self.reply = self.post({'body': 'c', 'parent_comment_id': self.on_task}).data['comment_id']
        Comment.objects.filter(pk=self.on_task).update(resolved_at='2026-11-17T00:00:00Z', resolved_by=self.owner)

    def ids(self, query=''):
        res = self.client_.get(self.url + query)
        self.assertEqual(res.status_code, 200, res.data)
        return [c['comment_id'] for c in res.data]

    def test_all_oldest_first(self):
        self.assertEqual(self.ids(), [self.on_issue, self.on_task, self.reply])

    def test_filters(self):
        self.assertEqual(self.ids(f'?issue_id={self.issue.pk}'), [self.on_issue])
        self.assertEqual(self.ids(f'?task_id={self.task.pk}'), [self.on_task, self.reply])
        self.assertEqual(self.ids('?resolved=true'), [self.on_task, self.reply])  # whole thread
        self.assertEqual(self.ids('?resolved=false'), [self.on_issue])

    def test_reply_shows_the_thread_state(self):
        data = {c['comment_id']: c for c in self.client_.get(self.url).data}
        self.assertTrue(data[self.reply]['resolved'])
        self.assertFalse(data[self.on_issue]['resolved'])

    def test_bad_filters_are_400(self):
        self.assertEqual(self.client_.get(self.url + '?resolved=yes').status_code, 400)
        self.assertEqual(self.client_.get(self.url + '?issue_id=abc').status_code, 400)

    def test_outsider_gets_403(self):
        self.assertEqual(api_client(make_user()).get(self.url).status_code, 403)


class EditDeleteCommentTests(CommentSetup, TestCase):
    """C3  PATCH / C4  DELETE  /api/comments/<comment_id>/"""

    def setUp(self):
        super().setUp()
        self.root = self.post({'body': '@민준호 처음', 'pin_x': 10, 'pin_y': 10}).data['comment_id']
        self.reply = self.post({'body': 'reply', 'parent_comment_id': self.root}).data['comment_id']
        self.root_url = f'/api/comments/{self.root}/'

    def patch(self, data, url=None, client=None):
        return (client or self.client_).patch(url or self.root_url, data, format='json')

    def test_edit_body_rereads_mentions(self):
        res = self.patch({'body': '@서연 으로 바꿀게요'})
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual((res.data['body'], res.data['mentions']), ('@서연 으로 바꿀게요', [self.seoyeon.pk]))
        self.assertEqual(list(CommentMention.objects.filter(comment_id=self.root).values_list('mentioned_user_id', flat=True)),
                         [self.seoyeon.pk])

    def test_move_the_pin(self):
        res = self.patch({'pin_x': 200, 'pin_y': 300})
        self.assertEqual((res.data['pin_x'], res.data['pin_y']), (200, 300))
        self.assertEqual(self.patch({'pin_x': 200}).status_code, 400)
        self.assertEqual(self.patch({'pin_x': 5000, 'pin_y': 1}).status_code, 400)
        self.assertEqual(self.patch({'pin_x': 1, 'pin_y': 1}, url=f'/api/comments/{self.reply}/').status_code, 400)

    def test_nothing_or_unknown_fields_are_400(self):
        self.assertEqual(self.patch({}).status_code, 400)
        self.assertEqual(self.patch({'issue_id': self.issue.pk}).status_code, 400)

    def test_only_the_author(self):
        mate = api_client(self.seoyeon)
        self.assertEqual(self.patch({'body': 'x'}, client=mate).status_code, 403)
        self.assertEqual(mate.delete(self.root_url).status_code, 403)
        self.assertEqual(api_client(make_user()).delete(self.root_url).status_code, 403)

    def test_delete_takes_the_replies(self):
        self.assertEqual(self.client_.delete(self.root_url).status_code, 204)
        self.assertFalse(Comment.objects.filter(pk__in=[self.root, self.reply]).exists())
        self.assertFalse(CommentMention.objects.exists())

    def test_delete_a_reply_only(self):
        self.assertEqual(self.client_.delete(f'/api/comments/{self.reply}/').status_code, 204)
        self.assertTrue(Comment.objects.filter(pk=self.root).exists())

    def test_missing_comment_is_404(self):
        self.assertEqual(self.client_.delete('/api/comments/999999/').status_code, 404)


class ResolveThreadTests(CommentSetup, TestCase):
    """C5  POST /api/comments/<comment_id>/resolve/"""

    def setUp(self):
        super().setUp()
        self.root = self.post({'body': 'root'}).data['comment_id']
        self.reply = self.post({'body': 'reply', 'parent_comment_id': self.root}).data['comment_id']
        self.url_ = f'/api/comments/{self.root}/resolve/'

    def test_resolve_then_reopen(self):
        mate = api_client(self.seoyeon)  # not the author: anyone on the project may resolve
        res = mate.post(self.url_)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual((res.data['resolved'], res.data['resolved_by']), (True, self.seoyeon.pk))
        self.assertIsNotNone(res.data['resolved_at'])
        res = mate.post(self.url_, {'resolved': False}, format='json')
        self.assertEqual((res.data['resolved'], res.data['resolved_by'], res.data['resolved_at']), (False, None, None))

    def test_resolving_twice_keeps_the_first_resolver(self):
        self.client_.post(self.url_)
        res = api_client(self.seoyeon).post(self.url_, {'resolved': True}, format='json')
        self.assertEqual(res.data['resolved_by'], self.minjun.pk)

    def test_the_whole_thread_shows_resolved(self):
        self.client_.post(self.url_)
        data = {c['comment_id']: c['resolved'] for c in self.client_.get(self.url).data}
        self.assertEqual(data, {self.root: True, self.reply: True})

    def test_replies_cannot_be_resolved_on_their_own(self):
        self.assertEqual(self.client_.post(f'/api/comments/{self.reply}/resolve/').status_code, 400)

    def test_outsider_gets_403(self):
        self.assertEqual(api_client(make_user()).post(self.url_).status_code, 403)
