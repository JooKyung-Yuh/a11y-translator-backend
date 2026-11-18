from django.conf import settings
from django.db import models

TYPES = ['mention', 'resolved', 'shared', 'assigned', 'transfer_request']


class Notification(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notifications')
    type = models.CharField(max_length=20)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    comment = models.ForeignKey('comments.Comment', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    scan = models.ForeignKey('scans.Scan', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    task = models.ForeignKey('tasks.Task', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    request = models.ForeignKey('tasks.TaskTransferRequest', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'notifications'
        ordering = ['-id']
        indexes = [models.Index(fields=['user', 'is_read', 'created_at'], name='ix_noti_inbox')]
        constraints = [models.CheckConstraint(condition=models.Q(type__in=TYPES), name='ck_noti_type')]
