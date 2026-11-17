from django.test import TestCase

from scans.tests import make_scan

from .models import Project
from .testing import add_member, api_client, make_page, make_project, make_team, make_user, make_version


class TeamProjectsTests(TestCase):
    """P1  GET / POST /api/teams/<team_id>/projects/"""

    def setUp(self):
        self.team = make_team()
        self.member = self.team.created_by
        self.url = f'/api/teams/{self.team.pk}/projects/'

    def test_member_creates_a_project(self):
        res = api_client(self.member).post(self.url, {'name': 'Web A', 'base_url': 'example.com/'}, format='json')
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(res.data['name'], 'Web A')
        self.assertEqual(res.data['base_url'], 'https://example.com')  # normalized like the frontend
        self.assertEqual((res.data['team_id'], res.data['created_by']), (self.team.pk, self.member.pk))
        self.assertEqual(sorted(res.data), ['base_url', 'created_at', 'created_by', 'name', 'project_id', 'team_id', 'updated_at'])
        project = Project.objects.get(pk=res.data['project_id'])
        self.assertEqual((project.team_id, project.created_by_id), (self.team.pk, self.member.pk))

    def test_non_member_gets_403(self):
        stranger = api_client(make_user('stranger'))
        self.assertEqual(stranger.get(self.url).status_code, 403)
        self.assertEqual(stranger.post(self.url, {'name': 'x', 'base_url': 'example.com'}, format='json').status_code, 403)
        self.assertEqual(Project.objects.count(), 0)

    def test_unknown_team_is_403_too(self):
        self.assertEqual(api_client(self.member).get('/api/teams/999999/projects/').status_code, 403)

    def test_anonymous_is_rejected(self):
        self.assertIn(api_client().get(self.url).status_code, (401, 403))

    def test_bad_input_is_400(self):
        client = api_client(self.member)
        for body in [{'name': 'x', 'base_url': 'intranet'}, {'name': 'x', 'base_url': 'ftp://example.com'},
                     {'name': 'x'}, {'base_url': 'example.com'}, {'name': '', 'base_url': 'example.com'},
                     {'name': 'n' * 101, 'base_url': 'example.com'}, {'name': 'x', 'base_url': 'https://u:p@example.com'}]:
            with self.subTest(body=body):
                self.assertEqual(client.post(self.url, body, format='json').status_code, 400)
        self.assertEqual(Project.objects.count(), 0)

    def test_error_message_is_the_user_facing_text(self):
        res = api_client(self.member).post(self.url, {'name': 'x', 'base_url': 'intranet'}, format='json')
        self.assertIn('도메인을 확인해 주세요', res.data['base_url'][0])

    def test_client_cannot_choose_team_or_creator(self):
        other = make_team()
        res = api_client(self.member).post(self.url, {'name': 'x', 'base_url': 'example.com', 'team_id': other.pk, 'created_by': 999, 'project_id': 5}, format='json')
        self.assertEqual((res.data['team_id'], res.data['created_by']), (self.team.pk, self.member.pk))
        self.assertNotEqual(res.data['project_id'], 5)

    def test_list_is_this_teams_projects_newest_first(self):
        old = make_project(self.team, name='old')
        new = make_project(self.team, name='new')
        make_project(name='other team')
        res = api_client(self.member).get(self.url)
        self.assertEqual(res.status_code, 200)
        self.assertIsInstance(res.data, list)  # plain array, no pagination wrapper
        self.assertEqual([p['name'] for p in res.data], ['new', 'old'])
        self.assertEqual({p['project_id'] for p in res.data}, {old.pk, new.pk})

    def test_any_team_member_can_use_it(self):
        colleague = make_user('colleague')
        add_member(self.team, colleague)
        self.assertEqual(api_client(colleague).get(self.url).status_code, 200)


class ProjectDetailTests(TestCase):
    """P2  GET /api/projects/<project_id>/"""

    def setUp(self):
        self.project = make_project()
        self.user = self.project.created_by
        self.url = f'/api/projects/{self.project.pk}/'

    def test_empty_project(self):
        res = api_client(self.user).get(self.url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual((res.data['pages'], res.data['versions'], res.data['latest_scans']), ([], [], []))
        self.assertEqual(res.data['base_url'], 'https://example.com')

    def test_pages_versions_and_latest_scans(self):
        p1, p2 = make_page(self.project, 'https://example.com/a'), make_page(self.project, 'https://example.com/b')
        v1, v2 = make_version(self.project), make_version(self.project)
        make_scan(self.user, version=v1, page=p1, target_url='https://example.com/a')
        s_a = make_scan(self.user, version=v2, page=p1, target_url='https://example.com/a')
        s_b = make_scan(self.user, version=v2, page=p2, target_url='https://example.com/b', status='done')
        res = api_client(self.user).get(self.url)
        self.assertEqual([p['url'] for p in res.data['pages']], ['https://example.com/a', 'https://example.com/b'])
        self.assertEqual([v['version_no'] for v in res.data['versions']], [2, 1])  # newest first
        self.assertEqual([s['scan_id'] for s in res.data['latest_scans']], [s_a.pk, s_b.pk])  # only the latest version's scans
        self.assertEqual(res.data['latest_scans'][1]['status'], 'done')
        self.assertEqual(sorted(res.data['latest_scans'][0]), sorted(['scan_id', 'version_id', 'page_id', 'target_url', 'status', 'scanned_by',
                                                                       'wcag_standard', 'viewport_width', 'page_height', 'error_message', 'scanned_at', 'filed_at']))

    def test_other_projects_data_is_not_mixed_in(self):
        other = make_project()
        make_page(other, 'https://other.com/x')
        make_version(other)
        res = api_client(self.user).get(self.url)
        self.assertEqual((res.data['pages'], res.data['versions']), ([], []))

    def test_non_member_gets_403(self):
        self.assertEqual(api_client(make_user('stranger')).get(self.url).status_code, 403)

    def test_missing_project_is_404(self):
        self.assertEqual(api_client(self.user).get('/api/projects/999999/').status_code, 404)

    def test_anonymous_is_rejected(self):
        self.assertIn(api_client().get(self.url).status_code, (401, 403))
