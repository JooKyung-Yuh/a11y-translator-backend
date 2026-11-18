"""A-12: notify() — the one way B/C create notifications.

The schema cannot enforce "exactly one target, matching type" with CHECK (cascading FKs), so it is enforced here.
"""
from .models import Notification

TARGET_FOR_TYPE = {
    'mention': 'comment',
    'resolved': 'task',
    'assigned': 'task',
    'shared': 'scan',
    'transfer_request': 'request',
}
SETTING_FOR_TYPE = {'mention': 'notify_mention', 'resolved': 'notify_resolved',
                    'assigned': 'notify_assigned', 'transfer_request': 'notify_assigned'}


def notify(user, type, actor=None, *, comment=None, scan=None, task=None, request=None):
    """Create one notification. Returns it, or None when the user turned that type off or caused it."""
    if type not in TARGET_FOR_TYPE:
        raise ValueError(f'unknown notification type: {type}')
    targets = {'comment': comment, 'scan': scan, 'task': task, 'request': request}
    given = [k for k, v in targets.items() if v is not None]
    if given != [TARGET_FOR_TYPE[type]]:
        raise ValueError(f'{type} needs exactly {TARGET_FOR_TYPE[type]}=, got {given}')
    if actor is not None and actor.pk == user.pk:
        return None
    pref = SETTING_FOR_TYPE.get(type)
    user_settings = getattr(user, 'settings', None)
    if pref and user_settings is not None and not getattr(user_settings, pref):
        return None
    return Notification.objects.create(user=user, type=type, actor=actor, **{k: v for k, v in targets.items() if v is not None})
