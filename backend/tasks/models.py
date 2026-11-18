from django.conf import settings
from django.db import models

TASK_STATUSES = ['todo', 'in_progress', 'in_review', 'done']
OPEN_STATUSES = ['todo', 'in_progress']
PRIORITIES = ['high', 'normal', 'low']
ASSIGN_METHODS = ['auto', 'manual', 'transfer', 'swap']
TRANSFER_STATUSES = ['pending', 'accepted', 'rejected', 'cancelled']


class RoleRule(models.Model):
    category = models.CharField(max_length=30, primary_key=True)
    work_role = models.CharField(max_length=20)

    class Meta:
        db_table = 'role_rules'


class Task(models.Model):
    project = models.ForeignKey('projects.Project', on_delete=models.CASCADE, related_name='tasks')
    source_issue = models.ForeignKey('scans.Issue', on_delete=models.SET_NULL, null=True, blank=True, related_name='tasks')
    issue_fingerprint = models.CharField(max_length=64, null=True, blank=True)
    title = models.CharField(max_length=255)
    description = models.TextField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=[(s, s) for s in TASK_STATUSES], default='todo')
    priority = models.CharField(max_length=10, choices=[(p, p) for p in PRIORITIES], default='normal')
    work_role = models.CharField(max_length=20, null=True, blank=True)
    assignee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_tasks')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, db_column='created_by', related_name='+')
    due_date = models.DateField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'tasks'
        ordering = ['id']
        indexes = [
            models.Index(fields=['project', 'status'], name='ix_tasks_board'),
            models.Index(fields=['assignee', 'status'], name='ix_tasks_queue'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['project', 'issue_fingerprint'], name='uq_task_fingerprint'),
            models.CheckConstraint(condition=models.Q(status__in=TASK_STATUSES), name='ck_task_status'),
            models.CheckConstraint(condition=models.Q(priority__in=PRIORITIES), name='ck_task_priority'),
        ]


class TaskAssignment(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='assignments')
    from_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    to_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    method = models.CharField(max_length=10)
    assigned_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, db_column='assigned_by', related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'task_assignments'
        ordering = ['id']
        constraints = [models.CheckConstraint(condition=models.Q(method__in=ASSIGN_METHODS), name='ck_asg_method')]


class TaskTransferRequest(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='transfer_requests')
    swap_task = models.ForeignKey(Task, on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    target_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='incoming_transfer_requests')
    message = models.CharField(max_length=500, null=True, blank=True)
    status = models.CharField(max_length=10, default='pending')
    created_at = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'task_transfer_requests'
        constraints = [models.CheckConstraint(condition=models.Q(status__in=TRANSFER_STATUSES), name='ck_tr_status')]
