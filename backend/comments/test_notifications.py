from unittest import mock

from django.test import TestCase

from tasks.test_notifications import calls
from tasks.testing import api_client, filed_scan, join, make_owned_project, make_user


@mock.patch('notifications.services.notify')
class MentionNotificationTests(TestCase):
    def setUp(self):
        self.project, self.owner = make_owned_project()
        self.minjun, self.seoyeon, self.jisu = make_user('민준'), make_user('서연'), make_user('지수')
        for u in (self.minjun, self.seoyeon, self.jisu):
            join(self.project.team, u, 'designer')
        self.scan = filed_scan(self.project)
        self.client_ = api_client(self.minjun)

    def test_mentioned_people_are_notified_but_not_the_author(self, notify):
        with self.captureOnCommitCallbacks(execute=True):
            res = self.client_.post(f'/api/scans/{self.scan.pk}/comments/', {'body': '@서연 @민준 메모'}, format='json')
        self.assertEqual(calls(notify), [(self.seoyeon.pk, 'mention', self.minjun.pk, {'comment': res.data['comment_id']})])

    def test_an_edit_notifies_only_the_newly_mentioned(self, notify):
        res = self.client_.post(f'/api/scans/{self.scan.pk}/comments/', {'body': '@서연 봐 주세요'}, format='json')
        with self.captureOnCommitCallbacks(execute=True):
            self.client_.patch(f'/api/comments/{res.data["comment_id"]}/', {'body': '@서연 @지수 봐 주세요'}, format='json')
        self.assertEqual(calls(notify), [(self.jisu.pk, 'mention', self.minjun.pk, {'comment': res.data['comment_id']})])
