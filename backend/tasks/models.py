from django.conf import settings
from django.db import models

# Tables follow docs/db/schema.sql (db_table, PK and column names).


class RoleRule(models.Model):
    """Issue category -> the work role that fixes it (auto-assignment, C-03). Seeded by migration 0002."""

    category = models.CharField(max_length=30, primary_key=True)
    work_role = models.CharField(max_length=20)

    class Meta:
        db_table = 'role_rules'

    def __str__(self):
        return f'{self.category} -> {self.work_role}'


class Task(models.Model):
    class Status(models.TextChoices):
        TODO = 'todo'
        IN_PROGRESS = 'in_progress'
        IN_REVIEW = 'in_review'
        DONE = 'done'

    class Priority(models.TextChoices):
        HIGH = 'high'
        NORMAL = 'normal'
        LOW = 'low'

    task_id = models.BigAutoField(primary_key=True)
    project = models.ForeignKey('projects.Project', on_delete=models.CASCADE, related_name='tasks')
    source_issue = models.ForeignKey('scans.Issue', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    issue_fingerprint = models.CharField(max_length=64, null=True, blank=True)
    title = models.CharField(max_length=255)
    description = models.TextField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.TODO)
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.NORMAL)
    work_role = models.CharField(max_length=20, null=True, blank=True)
    assignee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='assigned_tasks')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   db_column='created_by', related_name='+')
    due_date = models.DateField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'tasks'
        constraints = [
            # NULL fingerprints (manual tasks) do not collide: NULLs are distinct in a UNIQUE index (MySQL and SQLite)
            models.UniqueConstraint(fields=['project', 'issue_fingerprint'], name='UQ_task_fingerprint'),
            models.CheckConstraint(condition=models.Q(status__in=['todo', 'in_progress', 'in_review', 'done']), name='CK_task_status'),
            models.CheckConstraint(condition=models.Q(priority__in=['high', 'normal', 'low']), name='CK_task_priority'),
        ]

    def __str__(self):
        return f'#{self.pk} {self.title}'


class TaskAssignment(models.Model):
    """History of who held a task. Every change of tasks.assignee_id adds one row (C-03, C-07)."""

    class Method(models.TextChoices):
        AUTO = 'auto'
        MANUAL = 'manual'
        TRANSFER = 'transfer'
        SWAP = 'swap'

    assignment_id = models.BigAutoField(primary_key=True)
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='assignments')
    from_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    to_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    method = models.CharField(max_length=10, choices=Method.choices)
    assigned_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    db_column='assigned_by', related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'task_assignments'
        constraints = [
            models.CheckConstraint(condition=models.Q(method__in=['auto', 'manual', 'transfer', 'swap']), name='CK_asg_method'),
        ]


class TaskTransferRequest(models.Model):
    """"Take my task" (swap_task NULL) or "let's swap" (swap_task = the target's task)."""

    class Status(models.TextChoices):
        PENDING = 'pending'
        ACCEPTED = 'accepted'
        REJECTED = 'rejected'
        CANCELLED = 'cancelled'

    request_id = models.BigAutoField(primary_key=True)
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='transfer_requests')
    swap_task = models.ForeignKey(Task, on_delete=models.CASCADE, null=True, blank=True, related_name='swap_requests')
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    target_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    message = models.CharField(max_length=500, null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'task_transfer_requests'
        constraints = [
            models.CheckConstraint(condition=models.Q(status__in=['pending', 'accepted', 'rejected', 'cancelled']), name='CK_tr_status'),
        ]
