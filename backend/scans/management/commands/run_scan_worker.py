import time

from django.core.management.base import BaseCommand

from scans.services import claim_next, process, requeue_running


class Command(BaseCommand):
    help = 'Processes queued scans (Playwright + axe-core). Run exactly one worker: python manage.py run_scan_worker'

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true', help='exit when the queue is empty instead of waiting for more')
        parser.add_argument('--interval', type=float, default=2.0, help='seconds to wait when the queue is empty (default 2)')

    def handle(self, *args, once, interval, **options):
        if requeued := requeue_running():
            self.stdout.write(f'put {requeued} interrupted scan(s) back in the queue')
        try:
            while True:
                scan = claim_next()
                if scan is None:
                    if once:
                        return
                    time.sleep(interval)
                    continue
                self.stdout.write(f'scan {scan.pk}: {scan.target_url}')
                process(scan)
                self.stdout.write(f'  -> {scan.status}' + (f' ({scan.error_message})' if scan.error_message else ''))
        except KeyboardInterrupt:
            self.stdout.write('stopping')
