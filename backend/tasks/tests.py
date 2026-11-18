"""End-to-end flow of the oracle: team -> project -> scan -> tasks -> transfer -> comments -> notifications."""
import json
from pathlib import Path
from unittest import mock

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from notifications.models import Notification
from scans.ingest import ingest_axe_result
from scans.models import Scan
from tasks.models import Task, TaskAssignment

SAMPLE = json.loads((Path(__file__).resolve().parent.parent / 'scans' / 'fixtures' / 'sample_axe.json').read_text())


def fake_browse(scan):
    """Stand-in for Playwright: returns the sample axe result."""
    return SAMPLE, {'img.hero': (10, 20, 300, 200)}, 1800, b'\x89PNG fake', '<html></html>'


class Client:
    def __init__(self, test, email, name):
        self.api = APIClient()
        r = self.api.post('/api/auth/register/', {'email': email, 'password': 'pw123456!', 'name': name}, format='json')
        test.assertEqual(r.status_code, 201, r.data)
        self.id = r.data['user']['id']
        self.api.credentials(HTTP_AUTHORIZATION='Token ' + r.data['token'])

    def __getattr__(self, method):  # c.get(...), c.post(...) with JSON
        fn = getattr(self.api, method)
        return lambda url, data=None, **kw: fn(url, data, format='json', **kw)


@override_settings(MEDIA_ROOT='/tmp/a11y-oracle-test-media')
class OracleFlowTest(TestCase):
    def setUp(self):
        self.owner = Client(self, 'owner@x.com', 'owner')
        self.designer = Client(self, 'dana@x.com', 'dana')
        self.dev = Client(self, 'devin@x.com', 'devin')
        self.outsider = Client(self, 'eve@x.com', 'eve')

    def invite(self, team_id, client, email, role):
        inv = self.owner.post(f'/api/teams/{team_id}/invitations/', {'email': email, 'work_role': role})
        self.assertEqual(inv.status_code, 201, inv.data)
        acc = client.post(f'/api/invitations/{inv.data["token"]}/accept/')
        self.assertEqual(acc.status_code, 200, acc.data)
        again = client.post(f'/api/invitations/{inv.data["token"]}/accept/')
        self.assertEqual(again.status_code, 400)  # token can't be reused

    @mock.patch('scans.runner._browse', side_effect=fake_browse)
    def test_full_flow(self, _browse):
        team = self.owner.post('/api/teams/', {'name': 'Web', 'work_role': 'pm'}).data
        self.invite(team['id'], self.designer, 'dana@x.com', 'designer')
        self.invite(team['id'], self.dev, 'devin@x.com', 'developer')
        members = self.owner.get(f'/api/teams/{team["id"]}/members/').data
        self.assertEqual({m['work_role'] for m in members}, {'pm', 'designer', 'developer'})

        project = self.owner.post(f'/api/teams/{team["id"]}/projects/', {'name': 'Web A', 'base_url': 'https://a.com'}).data
        v1 = self.owner.post(f'/api/projects/{project["id"]}/versions/').data
        self.assertEqual(v1['version_no'], 1)
        page = self.owner.post(f'/api/projects/{project["id"]}/pages/', {'url': 'https://a.com/login'}).data
        self.assertEqual(self.owner.post(f'/api/projects/{project["id"]}/pages/', {'url': 'https://a.com/login'}).status_code, 400)

        # S1: filed scan -> runs synchronously -> issues -> tasks auto-created via scan_completed
        scan = self.owner.post('/api/scans/', {'target_url': 'https://a.com/login', 'version_id': v1['id'], 'page_id': page['id']})
        self.assertEqual(scan.status_code, 201, scan.data)
        self.assertEqual(scan.data['status'], 'done')
        self.assertEqual(scan.data['summary']['issues'], 2)
        issues = self.designer.get(f'/api/scans/{scan.data["id"]}/issues/?severity=critical').data
        self.assertEqual([i['rule_id'] for i in issues], ['image-alt'])
        detail = self.dev.get(f'/api/scans/{scan.data["id"]}/issues/{issues[0]["id"]}/').data
        self.assertEqual({s['role'] for s in detail['suggestions']}, {'designer', 'developer'})
        self.assertIsNotNone(detail['task'])

        tasks = {t['work_role']: t for t in self.owner.get(f'/api/projects/{project["id"]}/tasks/').data}
        self.assertEqual(tasks['designer']['assignee'], self.designer.id)   # color_contrast -> designer
        self.assertEqual(tasks['developer']['assignee'], self.dev.id)       # image-alt -> developer
        self.assertEqual(tasks['developer']['priority'], 'high')

        # K2 is idempotent: same fingerprints -> no duplicates
        again = self.owner.post(f'/api/scans/{scan.data["id"]}/tasks/')
        self.assertEqual((len(again.data['created']), len(again.data['linked'])), (0, 2))

        # K5/K6: designer hands her task to the developer, developer accepts
        tr = self.designer.post(f'/api/tasks/{tasks["designer"]["id"]}/transfer-requests/', {'target_user_id': self.dev.id, 'message': 'pls'})
        self.assertEqual(tr.status_code, 201, tr.data)
        self.assertEqual(self.owner.post(f'/api/transfer-requests/{tr.data["id"]}/accept/').status_code, 403)
        ok = self.dev.post(f'/api/transfer-requests/{tr.data["id"]}/accept/')
        self.assertEqual(ok.data['status'], 'accepted')
        t = Task.objects.get(pk=tasks['designer']['id'])
        self.assertEqual(t.assignee_id, self.dev.id)
        self.assertEqual(list(TaskAssignment.objects.filter(task=t).values_list('method', flat=True)), ['auto', 'transfer'])

        # K3: status change, done sets completed_at
        done = self.dev.patch(f'/api/tasks/{t.id}/', {'status': 'done'})
        self.assertIsNotNone(done.data['completed_at'])
        self.assertEqual(self.dev.patch(f'/api/tasks/{t.id}/', {'status': 'complete'}).status_code, 400)

        # C2: pinned comment with @mention -> comment_mentions + notification
        c = self.designer.post(f'/api/scans/{scan.data["id"]}/comments/',
                               {'body': '@devin 이 버튼 대비 확인 부탁', 'pin_x': 320, 'pin_y': 540, 'task': t.id})
        self.assertEqual(c.status_code, 201, c.data)
        self.assertEqual(c.data['mentions'], [self.dev.id])
        self.assertEqual(self.dev.post(f'/api/comments/{c.data["id"]}/resolve/').data['resolved_by'], self.dev.id)
        self.assertEqual(self.dev.patch(f'/api/comments/{c.data["id"]}/', {'body': 'x'}).status_code, 403)

        # N1/N2: developer got assigned + transfer_request + mention
        types = {n['type'] for n in self.dev.get('/api/notifications/').data}
        self.assertTrue({'assigned', 'transfer_request', 'mention'} <= types, types)
        self.dev.post('/api/notifications/read/', {})
        self.assertEqual(self.dev.get('/api/notifications/?unread=true').data, [])

        # outsider sees nothing
        for url in [f'/api/projects/{project["id"]}/', f'/api/scans/{scan.data["id"]}/issues/',
                    f'/api/projects/{project["id"]}/tasks/', f'/api/teams/{team["id"]}/members/']:
            self.assertIn(self.outsider.get(url).status_code, (403, 404), url)

    @mock.patch('scans.runner._browse', side_effect=fake_browse)
    def test_unfiled_scan_inbox_and_file(self, _browse):
        team = self.owner.post('/api/teams/', {'name': 'Web'}).data
        project = self.owner.post(f'/api/teams/{team["id"]}/projects/', {'name': 'A', 'base_url': 'https://a.com'}).data
        v = self.owner.post(f'/api/projects/{project["id"]}/versions/').data
        p = self.owner.post(f'/api/projects/{project["id"]}/pages/', {'url': 'https://a.com/'}).data
        s = self.owner.post('/api/scans/', {'target_url': 'https://a.com/'}).data
        self.assertEqual([x['id'] for x in self.owner.get('/api/scans/?unfiled=true').data], [s['id']])
        self.assertEqual(self.outsider.get(f'/api/scans/{s["id"]}/').status_code, 404)
        filed = self.owner.post(f'/api/scans/{s["id"]}/file/', {'version_id': v['id'], 'page_id': p['id']})
        self.assertEqual(filed.status_code, 200, filed.data)
        self.assertEqual(self.owner.get('/api/scans/?unfiled=true').data, [])

    def test_failed_scan_records_error(self):
        with mock.patch('scans.runner._browse', side_effect=RuntimeError('net::ERR_NAME_NOT_RESOLVED')):
            s = self.owner.post('/api/scans/', {'target_url': 'https://nope.invalid/'}).data
        self.assertEqual(s['status'], 'failed')
        self.assertIn('ERR_NAME_NOT_RESOLVED', s['error_message'])

    def test_auto_assign_balances_load(self):
        from teams.models import Team, TeamMember
        from projects.models import Project, ProjectPage, ProjectVersion
        from accounts.models import User
        from tasks.services import generate_tasks
        team = Team.objects.create(name='T', created_by_id=self.owner.id)
        d1, d2 = User.objects.get(pk=self.designer.id), User.objects.get(pk=self.outsider.id)
        TeamMember.objects.create(team=team, user=d1, work_role='designer')
        TeamMember.objects.create(team=team, user=d2, work_role='designer')
        project = Project.objects.create(team=team, name='P', base_url='https://b.com', created_by_id=self.owner.id)
        v = ProjectVersion.objects.create(project=project, version_no=1, created_by_id=self.owner.id)
        assignees = []
        for path in ['/a', '/b', '/c', '/d']:
            pg = ProjectPage.objects.create(project=project, url='https://b.com' + path)
            scan = Scan.objects.create(version=v, page=pg, target_url=pg.url, scanned_by_id=self.owner.id, status='done')
            ingest_axe_result(scan, {'violations': [SAMPLE['violations'][0]]})
            created, _ = generate_tasks(scan)
            assignees.append(created[0].assignee_id)
        self.assertEqual(assignees, [d1.id, d2.id, d1.id, d2.id])  # fewest open tasks, tie -> earliest joined
