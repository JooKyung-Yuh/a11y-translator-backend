from django.dispatch import Signal

# Sent when a scan reaches status=done. kwargs: scan
scan_completed = Signal()
