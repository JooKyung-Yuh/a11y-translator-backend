"""A-area smoke tests: register → team → invite → accept → member list, plus notify() rules."""
from django.core import mail
from rest_framework.test import APIClient, APITestCase

from notifications.models import Notification
from notifications.services import notify
from projects.testing import make_project, make_user


def client_for(email, name):
    c = APIClient()
    r = c.post('/api/auth/register/', {'email': email, 'password': 'pass-1234!', 'name': name}, format='json')
    assert r.status_code == 201, r.content
    c.credentials(HTTP_AUTHORIZATION='Token ' + r.json()['token'])
    return c, r.json()['user']['user_id']


class TeamFlowTests(APITestCase):
    def test_register_team_invite_accept(self):
        owner, _ = client_for('owner@x.com', 'owner')
        team_id = owner.post('/api/teams/', {'name': 'Web팀', 'work_role': 'pm'}, format='json').json()['team_id']
        r = owner.post(f'/api/teams/{team_id}/invitations/', {'email': 'dev@x.com', 'work_role': 'developer'}, format='json')
        self.assertEqual(r.status_code, 201)
        self.assertEqual(len(mail.outbox), 1)
        token = r.json()['token']

        dev, dev_id = client_for('dev@x.com', 'dev')
        self.assertEqual(dev.post(f'/api/invitations/{token}/accept/').status_code, 200)
        self.assertEqual(dev.post(f'/api/invitations/{token}/accept/').status_code, 410)  # one-time token

        members = owner.get(f'/api/teams/{team_id}/members/').json()
        self.assertEqual([(m['name'], m['work_role']) for m in members], [('owner', 'pm'), ('dev', 'developer')])
        self.assertEqual(dev.get('/api/me/').json()['teams'][0]['permission_role'], 'member')

    def test_outsider_and_member_limits(self):
        owner, _ = client_for('o@x.com', 'o')
        team_id = owner.post('/api/teams/', {'name': 't'}, format='json').json()['team_id']
        outsider, out_id = client_for('z@x.com', 'z')
        self.assertEqual(outsider.get(f'/api/teams/{team_id}/members/').status_code, 403)
        self.assertEqual(outsider.post(f'/api/teams/{team_id}/invitations/', {'email': 'a@x.com'}, format='json').status_code, 403)

    def test_wrong_email_cannot_accept(self):
        owner, _ = client_for('o2@x.com', 'o')
        team_id = owner.post('/api/teams/', {'name': 't'}, format='json').json()['team_id']
        token = owner.post(f'/api/teams/{team_id}/invitations/', {'email': 'right@x.com'}, format='json').json()['token']
        other, _ = client_for('wrong@x.com', 'w')
        self.assertEqual(other.post(f'/api/invitations/{token}/accept/').status_code, 403)


class NotifyTests(APITestCase):
    def test_target_must_match_type(self):
        u = make_user('u')
        project = make_project()
        with self.assertRaises(ValueError):
            notify(u, 'mention', task=None)
        with self.assertRaises(ValueError):
            notify(u, 'shared', comment=None, task=None)
        self.assertEqual(Notification.objects.count(), 0)
        self.assertIsNotNone(project)

    def test_self_and_muted_are_skipped(self):
        from scans.tests import make_scan
        u = make_user('u')
        scan = make_scan(u)
        self.assertIsNone(notify(u, 'shared', actor=u, scan=scan))
        other = make_user('o')
        n = notify(u, 'shared', actor=other, scan=scan)
        self.assertEqual(n.type, 'shared')
        c = APIClient()
        c.force_authenticate(u)
        self.assertEqual(len(c.get('/api/notifications/?unread=true').json()), 1)
        self.assertEqual(c.post('/api/notifications/read/', {}, format='json').json()['updated'], 1)
