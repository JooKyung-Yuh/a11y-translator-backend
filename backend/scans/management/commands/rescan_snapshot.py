from django.core.management.base import BaseCommand, CommandError

from scans.models import Scan
from scans.services import InvalidScanRequest, compare_scans, rescan_from_snapshot


class Command(BaseCommand):
    help = ('Scan the saved page copy of a finished scan again, without the network. Creates a new (unfiled) scan and '
            'compares its issues with the original.  Usage: python manage.py rescan_snapshot <scan_id>')

    def add_arguments(self, parser):
        parser.add_argument('scan_id', type=int)

    def handle(self, *args, scan_id, **options):
        scan = Scan.objects.filter(pk=scan_id).first()
        if scan is None:
            raise CommandError(f'scan {scan_id} does not exist')
        try:
            again = rescan_from_snapshot(scan)
        except InvalidScanRequest as e:
            raise CommandError(str(e)) from None

        self.stdout.write(f'scan {scan.pk} (copy of {scan.target_url}) -> new scan {again.pk}: {again.status}')
        if again.status != Scan.Status.DONE:
            raise CommandError(again.error_message or 'the replay failed')
        diff = compare_scans(scan, again)
        self.stdout.write(f'  same issues: {len(diff["same"])}')
        self.stdout.write(f'  only in the original: {", ".join(diff["only_before"]) or "(none)"}')
        self.stdout.write(f'  only in the replay:   {", ".join(diff["only_after"]) or "(none)"}')
