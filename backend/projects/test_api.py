from unittest import mock

from django.db import IntegrityError
from django.test import TestCase

from scans.tests import make_scan

from .models import Project, ProjectPage, ProjectVersion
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
                                                                       'wcag_standard', 'viewport_width', 'page_height', 'screenshot_url', 'error_message', 'scanned_at', 'filed_at']))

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


class VersionCreateTests(TestCase):
    """P3  POST /api/projects/<project_id>/versions/"""

    def setUp(self):
        self.project = make_project()
        self.user = self.project.created_by
        self.url = f'/api/projects/{self.project.pk}/versions/'

    def test_version_numbers_count_up(self):
        client = api_client(self.user)
        nos = [client.post(self.url).data['version_no'] for _ in range(3)]
        self.assertEqual(nos, [1, 2, 3])

    def test_response_and_row(self):
        res = api_client(self.user).post(self.url)
        self.assertEqual(res.status_code, 201)
        self.assertEqual(sorted(res.data), ['created_at', 'created_by', 'project_id', 'version_id', 'version_no'])
        v = ProjectVersion.objects.get(pk=res.data['version_id'])
        self.assertEqual((v.project_id, v.created_by_id), (self.project.pk, self.user.pk))

    def test_numbering_is_per_project(self):
        other = make_project()
        make_version(other)
        make_version(other)
        self.assertEqual(api_client(self.user).post(self.url).data['version_no'], 1)

    def test_next_is_max_plus_one_even_with_gaps(self):
        make_version(self.project, 1)
        make_version(self.project, 5)
        self.assertEqual(api_client(self.user).post(self.url).data['version_no'], 6)

    def test_lost_race_retries(self):
        real_create = ProjectVersion.objects.create
        calls = []

        def flaky(**kw):
            calls.append(kw['version_no'])
            if len(calls) == 1:
                raise IntegrityError('duplicate version_no')
            return real_create(**kw)

        with mock.patch.object(ProjectVersion.objects, 'create', side_effect=flaky):
            res = api_client(self.user).post(self.url)
        self.assertEqual((res.status_code, res.data['version_no'], len(calls)), (201, 1, 2))

    def test_gives_up_with_409_not_500(self):
        with mock.patch.object(ProjectVersion.objects, 'create', side_effect=IntegrityError('dup')):
            res = api_client(self.user).post(self.url)
        self.assertEqual(res.status_code, 409)
        self.assertEqual(ProjectVersion.objects.count(), 0)

    def test_permissions(self):
        self.assertEqual(api_client(make_user('stranger')).post(self.url).status_code, 403)
        self.assertEqual(api_client(self.user).post('/api/projects/999999/versions/').status_code, 404)
        self.assertIn(api_client().post(self.url).status_code, (401, 403))
        self.assertEqual(api_client(self.user).get(self.url).status_code, 405)
        self.assertEqual(ProjectVersion.objects.count(), 0)


class PageCreateTests(TestCase):
    """P4  POST /api/projects/<project_id>/pages/"""

    def setUp(self):
        self.project = make_project()
        self.user = self.project.created_by
        self.url = f'/api/projects/{self.project.pk}/pages/'

    def post(self, body, user=None):
        return api_client(user or self.user).post(self.url, body, format='json')

    def test_registers_a_normalized_url(self):
        res = self.post({'url': 'Example.com/about/'})
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual((res.data['url'], res.data['title'], res.data['project_id']), ('https://example.com/about', None, self.project.pk))
        self.assertEqual(sorted(res.data), ['created_at', 'page_id', 'project_id', 'title', 'url'])

    def test_title_is_optional_and_kept(self):
        self.assertEqual(self.post({'url': 'example.com/a', 'title': 'About'}).data['title'], 'About')

    def test_same_url_twice_is_409_even_when_written_differently(self):
        self.assertEqual(self.post({'url': 'https://example.com/a'}).status_code, 201)
        for again in ['https://example.com/a', 'example.com/a/', 'HTTPS://EXAMPLE.COM/a#top']:
            with self.subTest(again=again):
                res = self.post({'url': again})
                self.assertEqual(res.status_code, 409)
        self.assertEqual(ProjectPage.objects.filter(project=self.project).count(), 1)

    def test_still_usable_after_a_409(self):
        self.post({'url': 'example.com/a'})
        self.post({'url': 'example.com/a'})
        self.assertEqual(self.post({'url': 'example.com/b'}).status_code, 201)  # the failed insert did not poison the transaction

    def test_same_url_in_another_project_is_fine(self):
        make_page(make_project(), 'https://example.com/a')
        self.assertEqual(self.post({'url': 'https://example.com/a'}).status_code, 201)

    def test_query_makes_a_different_page(self):
        self.assertEqual(self.post({'url': 'example.com/board?id=1'}).status_code, 201)
        self.assertEqual(self.post({'url': 'example.com/board?id=2'}).status_code, 201)

    def test_bad_input_is_400(self):
        for body in [{}, {'url': ''}, {'url': 'intranet'}, {'url': 'ftp://example.com'}, {'url': 'https://u:p@example.com'},
                     {'url': 'example.com/' + 'x' * 700}, {'url': 'example.com', 'title': 't' * 256}]:
            with self.subTest(body=body):
                self.assertEqual(self.post(body).status_code, 400)
        self.assertEqual(ProjectPage.objects.count(), 0)

    def test_client_cannot_choose_project_or_id(self):
        other = make_project()
        res = self.post({'url': 'example.com/a', 'project_id': other.pk, 'page_id': 7})
        self.assertEqual((res.data['project_id'], ProjectPage.objects.get().project_id), (self.project.pk, self.project.pk))
        self.assertNotEqual(res.data['page_id'], 7)

    def test_permissions(self):
        self.assertEqual(self.post({'url': 'example.com/a'}, user=make_user('stranger')).status_code, 403)
        self.assertEqual(api_client(self.user).post('/api/projects/999999/pages/', {'url': 'example.com/a'}, format='json').status_code, 404)
        self.assertIn(api_client().post(self.url, {'url': 'example.com/a'}, format='json').status_code, (401, 403))
        self.assertEqual(ProjectPage.objects.count(), 0)
