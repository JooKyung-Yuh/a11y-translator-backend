"""seed_demo: one command gives every developer the same starting data, saved through the real scan pipeline."""
import io

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from notifications.models import Notification
from scans.models import Scan
from scans.testsite import MediaMixin, png_size
from tasks.models import Task
from teams.management.commands.seed_demo import ACCOUNTS, DEMO_PASSWORD, PAGE_HEIGHT, TEAM_NAME
from teams.models import Team, TeamMember


@override_settings(DEBUG=True)
class SeedDemoTests(MediaMixin, TestCase):
    def seed(self) -> str:
        out = io.StringIO()
        with self.captureOnCommitCallbacks(execute=True):  # tasks and notifications are created when the scan commits
            call_command('seed_demo', stdout=out)
        return out.getvalue()

    def test_creates_accounts_team_project_and_a_finished_scan(self):
        self.seed()
        team = Team.objects.get(name=TEAM_NAME)
        roles = dict(TeamMember.objects.filter(team=team).values_list('user__email', 'work_role'))
        self.assertEqual(roles, {email: work_role for email, _, work_role, _ in ACCOUNTS})
        self.assertEqual(Team.objects.count(), 2)  # plus the empty team for switching
        scan = Scan.objects.get()
        self.assertEqual((scan.status, scan.version.project.team_id, scan.issues.count()), ('done', team.pk, 7))
        self.assertEqual(png_size(self.screenshot_path(scan).read_bytes()), (1440, PAGE_HEIGHT))
        self.assertTrue(self.client.login(email=ACCOUNTS[0][0], password=DEMO_PASSWORD))

    def test_tasks_are_assigned_by_work_role_and_announced(self):
        self.seed()
        self.assertEqual(Task.objects.count(), 7)
        users = {u.email: u for u in get_user_model().objects.all()}
        for email, _, work_role, _ in ACCOUNTS:
            mine = Task.objects.filter(assignee=users[email])
            self.assertTrue(mine.exists(), work_role)
            self.assertEqual(set(mine.values_list('work_role', flat=True)), {work_role})
            self.assertEqual(Notification.objects.filter(user=users[email], type='assigned').count(), mine.count())

    def test_running_it_again_changes_nothing(self):
        self.seed()
        self.assertIn('already exists', self.seed())
        self.assertEqual((get_user_model().objects.count(), Scan.objects.count(), Task.objects.count()), (3, 1, 7))

    def test_refuses_without_debug(self):
        with override_settings(DEBUG=False), self.assertRaisesMessage(CommandError, 'DEBUG'):
            call_command('seed_demo')
        self.assertFalse(get_user_model().objects.exists())
