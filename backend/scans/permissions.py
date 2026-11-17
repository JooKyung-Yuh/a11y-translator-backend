from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied
from teams.permissions import can_access_project  # provided by A (A-04)

from .models import Scan


def can_access_scan(user, scan: Scan) -> bool:
    """A filed scan follows its project; an unfiled scan (no version yet) belongs to whoever ran it (README)."""
    if not (user and user.is_authenticated):
        return False
    if scan.version_id is None:
        return scan.scanned_by_id == user.pk
    return can_access_project(user, scan.version.project)


def get_scan_for(user, scan_id) -> Scan:
    """404 when the scan does not exist, 403 when the user may not see it."""
    scan = get_object_or_404(Scan.objects.select_related('version__project'), pk=scan_id)
    if not can_access_scan(user, scan):
        raise PermissionDenied()
    return scan
