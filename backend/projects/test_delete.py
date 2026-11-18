"""P6  DELETE /api/projects/<project_id>/"""
from django.apps import apps
from django.test import TestCase

from scans import storage
from scans.models import Issue, Scan
from scans.testsite import PNG, MediaMixin
from scans.tests import make_issue, make_scan
from tasks.models import Task

from .models import Project, ProjectPage, ProjectVersion
from .testing import add_member, api_client, make_page, make_project, make_user, make_version


def set_role(project, user, role):
    apps.get_model('teams', 'TeamMember').objects.filter(team=project.team, user=user).update(permission_role=role)


class ProjectDeleteTests(MediaMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.project = make_project()
        self.creator = self.project.created_by
        self.url = f'/api/projects/{self.project.pk}/'

    def delete(self, user):
        with self.captureOnCommitCallbacks(execute=True):  # files are removed once the rows are gone
            return api_client(user).delete(self.url)

    def filed_scan(self):
        scan = make_scan(self.creator, version=make_version(self.project), page=make_page(self.project), status='done')
        scan.screenshot_url = storage.save_screenshot(scan.pk, PNG)
        scan.save(update_fields=['screenshot_url'])
        return scan

    def test_creator_deletes_the_project_and_everything_in_it(self):
        scan = self.filed_scan()
        issue = make_issue(scan, fingerprint='f1')
        Task.objects.create(project=self.project, source_issue=issue, issue_fingerprint='f1', title='t', work_role='developer')
        res = self.delete(self.creator)
        self.assertEqual((res.status_code, res.content), (204, b''))
        counts = [m.objects.count() for m in (Project, ProjectVersion, ProjectPage, Scan, Issue, Task)]
        self.assertEqual(counts, [0] * 6)
        self.assertFalse(self.screenshot_path(scan).exists())

    def test_team_admin_who_did_not_create_it_may_delete(self):
        admin = make_user('admin')
        add_member(self.project.team, admin)
        set_role(self.project, admin, 'admin')
        self.assertEqual(self.delete(admin).status_code, 204)

    def test_ordinary_member_may_not(self):
        member = make_user('member')
        add_member(self.project.team, member)
        res = self.delete(member)
        self.assertEqual(res.status_code, 403)
        self.assertIn('삭제', res.data['detail'])
        self.assertTrue(Project.objects.filter(pk=self.project.pk).exists())

    def test_outsider_and_anonymous_are_refused_and_missing_is_404(self):
        self.assertEqual(self.delete(make_user('outsider')).status_code, 403)
        self.assertEqual(self.delete(None).status_code, 401)
        self.assertEqual(api_client(self.creator).delete('/api/projects/999999/').status_code, 404)

    def test_other_projects_and_unfiled_scans_are_untouched(self):
        other = make_project(team=self.project.team)
        make_version(other)
        unfiled = make_scan(self.creator)
        self.delete(self.creator)
        self.assertEqual((list(Project.objects.all()), other.versions.count()), ([other], 1))
        self.assertTrue(Scan.objects.filter(pk=unfiled.pk).exists())

    def test_a_file_another_scan_still_uses_is_kept(self):
        scan = self.filed_scan()
        rescan = make_scan(self.creator, screenshot_url=scan.screenshot_url)  # unfiled, points at the same file
        self.delete(self.creator)
        self.assertTrue(Scan.objects.filter(pk=rescan.pk).exists())
        self.assertTrue(self.screenshot_path(scan).exists())
