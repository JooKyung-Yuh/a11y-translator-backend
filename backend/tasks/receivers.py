from django.dispatch import receiver

from scans.signals import scan_completed
from .services import generate_tasks


@receiver(scan_completed)
def tasks_from_scan(sender, scan, **kwargs):
    """Filed scans turn their issues into tasks as soon as they finish."""
    if scan.project is not None:
        generate_tasks(scan, actor=scan.scanned_by)
