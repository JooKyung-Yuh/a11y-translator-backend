from .models import Notification

# notification type -> the one target column it must carry
TARGET_BY_TYPE = {
    'mention': 'comment',
    'resolved': 'task',
    'assigned': 'task',
    'shared': 'scan',
    'transfer_request': 'request',
}


def notify(user, type, actor=None, *, comment=None, scan=None, task=None, request=None):
    """Create one notification. Exactly the target column for `type` must be given."""
    targets = {'comment': comment, 'scan': scan, 'task': task, 'request': request}
    expected = TARGET_BY_TYPE.get(type)
    if expected is None:
        raise ValueError(f'unknown notification type: {type}')
    given = [k for k, v in targets.items() if v is not None]
    if given != [expected]:
        raise ValueError(f'{type} needs only {expected}, got {given}')
    if user is None or (actor is not None and user.pk == actor.pk):
        return None  # nobody to tell, or telling people about their own action
    return Notification.objects.create(user=user, type=type, actor=actor, **targets)
