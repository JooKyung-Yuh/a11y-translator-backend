from django.dispatch import Signal

# Sent once when a scan reaches status = done (after the surrounding transaction commits).
# Receivers get: sender=Scan, scan=<Scan>. Connect with:
#     from scans.signals import scan_completed
#     scan_completed.connect(handler)           # def handler(sender, scan, **kwargs)
# Provided to C (C-03 generates tasks from the scan's issues). Only scans.services.complete_scan() sends it.
scan_completed = Signal()
