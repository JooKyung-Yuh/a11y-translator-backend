from django.core.management.base import BaseCommand

from scans.runner import run_scan


class Command(BaseCommand):
    help = 'Run (or re-run) one scan by id: python manage.py run_scan 3'

    def add_arguments(self, parser):
        parser.add_argument('scan_id', type=int)

    def handle(self, scan_id, **opts):
        scan = run_scan(scan_id)
        self.stdout.write(f'scan {scan.id}: {scan.status} ({scan.issues.count()} issues) {scan.error_message or ""}')
