"""Notifications (C-09) go through A's notifications.services.notify (signature agreed in the team plan).

Sent only after the change is committed, never to the person who caused it, and a failure inside notify() is
logged without undoing the change (same idea as scans.services using send_robust for scan_completed).
"""
import logging

from django.contrib.auth import get_user_model
from django.db import transaction

logger = logging.getLogger(__name__)


def notify_later(user_id, type, actor=None, **targets) -> None:
    """type: assigned (task=) | transfer_request (request=) | mention (comment=)."""
    if user_id is None or (actor is not None and actor.pk == user_id):
        return

    def send():
        from notifications import services  # looked up at send time: A's app, and patchable in tests

        try:
            services.notify(get_user_model().objects.get(pk=user_id), type, actor=actor, **targets)
        except Exception:
            logger.exception('notify(%s, %r) failed', user_id, type)

    transaction.on_commit(send)
