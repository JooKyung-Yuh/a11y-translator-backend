import logging

from django.db import transaction

from .models import Scan
from .signals import scan_completed

logger = logging.getLogger(__name__)


def _announce(scan: Scan) -> None:
    # send_robust: a failing receiver (another app's code) must not break the scan or the other receivers
    for receiver, result in scan_completed.send_robust(sender=Scan, scan=scan):
        if isinstance(result, Exception):
            logger.error('scan_completed receiver %r failed for scan %s', receiver, scan.pk, exc_info=result)


def complete_scan(scan: Scan) -> bool:
    """queued/running -> done, then announce `scan_completed`. The only place that sets status=done.

    Returns False and sends nothing when the scan is not in a state that can complete (already done,
    failed), so each scan is announced at most once even if two callers race.
    """
    changed = Scan.objects.filter(pk=scan.pk, status__in=[Scan.Status.QUEUED, Scan.Status.RUNNING]).update(
        status=Scan.Status.DONE, error_message=None
    )
    if not changed:
        return False
    scan.status, scan.error_message = Scan.Status.DONE, None
    transaction.on_commit(lambda: _announce(scan))
    return True
