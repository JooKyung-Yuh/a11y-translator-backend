"""Fills a local database with one shared starting point: three accounts (one per work role), a team,
a project and a finished scan, so task auto-assignment, hand-over, mentions and notifications can be tried
right after `migrate`. The scan is the checked-in sample result (no browser, no network) saved through the
real pipeline, so tasks and notifications are created exactly as after a real scan.

    python manage.py seed_demo        # safe to run again: does nothing when the demo team exists
"""
import json
import struct
import zlib
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from projects.models import Project
from projects.services import create_version, register_page
from scans.runner import RunResult
from scans.services import create_scan, process
from teams.models import Team, TeamMember

DEMO_PASSWORD = 'demo-pass-1234'  # local accounts only: the command refuses to run unless DEBUG is on
ACCOUNTS = [  # (email, name, work_role, permission_role) -- the first one owns the teams
    ('designer@example.com', '디자이너 데모', 'designer', 'owner'),
    ('developer@example.com', '개발자 데모', 'developer', 'member'),
    ('pm@example.com', 'PM 데모', 'pm', 'member'),
]
TEAM_NAME = 'A11y 데모 팀'
SECOND_TEAM_NAME = '사이드 프로젝트'  # a second, empty team to try switching team spaces
PAGE_HEIGHT = 2400
SAMPLE = Path(settings.BASE_DIR) / 'scans' / 'testdata' / 'axe_raw_sample.json'


def placeholder_png(width: int, height: int) -> bytes:
    """A plain light-grey image: the sample scan has no real capture, but clients expect one of this size."""

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data))

    rows = (b'\x00' + b'\xf2' * width) * height  # 8-bit greyscale, no filter
    header = struct.pack('>IIBBBBB', width, height, 8, 0, 0, 0, 0)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) + chunk(b'IDAT', zlib.compress(rows, 9)) + chunk(b'IEND', b'')


def sample_run(url, standard, *, viewport_width, **options) -> RunResult:
    """Stands in for scans.runner.run_scan: returns the sample axe result instead of opening a browser."""
    raw = json.loads(SAMPLE.read_text(encoding='utf-8'))
    return RunResult(raw=raw, screenshot=placeholder_png(viewport_width, PAGE_HEIGHT), page_height=PAGE_HEIGHT)


class Command(BaseCommand):
    help = 'Creates demo accounts, a team, a project and a finished sample scan for local development.'

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError('seed_demo creates accounts with a known password; it only runs with DEBUG on.')
        if Team.objects.filter(name=TEAM_NAME).exists():
            self.stdout.write(f'"{TEAM_NAME}" already exists, nothing to do.')
            return
        taken = get_user_model().objects.filter(email__in=[a[0] for a in ACCOUNTS]).values_list('email', flat=True)
        if taken:
            raise CommandError(f'these demo addresses are already registered: {", ".join(sorted(taken))}')

        with transaction.atomic():
            users = [get_user_model().objects.create_user(email, DEMO_PASSWORD, name=name) for email, name, *_ in ACCOUNTS]
            owner = users[0]
            team = Team.objects.create(name=TEAM_NAME, created_by=owner)
            for user, (*_, work_role, permission_role) in zip(users, ACCOUNTS):
                TeamMember.objects.create(team=team, user=user, permission_role=permission_role, work_role=work_role)
            second = Team.objects.create(name=SECOND_TEAM_NAME, created_by=owner)
            TeamMember.objects.create(team=second, user=owner, permission_role='owner', work_role=ACCOUNTS[0][2])

            raw = json.loads(SAMPLE.read_text(encoding='utf-8'))
            project = Project.objects.create(team=team, name=raw['title'], base_url='https://example.com', created_by=owner)
            scan = create_scan(owner, raw['url'], create_version(project, owner), register_page(project, raw['url'], raw['title']))

        process(scan, run=sample_run)  # outside the transaction: tasks and notifications are made when the scan commits
        if scan.status != scan.Status.DONE:
            raise CommandError(f'the sample scan did not finish: {scan.error_message}')

        self.stdout.write(self.style.SUCCESS(f'Seeded "{TEAM_NAME}": project "{project.name}", scan {scan.pk} ({scan.issues.count()} issues).'))
        self.stdout.write(f'Sign in with password {DEMO_PASSWORD}:')
        for email, name, work_role, permission_role in ACCOUNTS:
            self.stdout.write(f'  {email}  ({work_role}, {permission_role})')
