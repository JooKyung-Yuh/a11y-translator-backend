"""Task rules: tasks from scan issues + auto-assignment (C-03) and every change of assignee."""
from django.db import IntegrityError, transaction
from django.db.models import Count
from django.utils import timezone

from . import team
from .assign import OPEN_STATUSES, choose_assignee, priority_for
from .models import RoleRule, Task, TaskAssignment

FALLBACK_CATEGORY = 'other'  # role_rules row used for a category without its own row


class TaskError(ValueError):
    """Message is meant to be shown to the user as is."""


def role_rules() -> dict[str, str]:
    return dict(RoleRule.objects.values_list('category', 'work_role'))


def pick_assignee(team_id, work_role) -> int | None:
    """README K2: the team member with this work_role who has the fewest open tasks (todo + in_progress)
    across the team's projects; ties -> earliest joined_at. None when the team has nobody with that role."""
    candidates = team.members_with_role(team_id, work_role)
    if not candidates:
        return None
    counts = dict(
        Task.objects.filter(project__team_id=team_id, assignee_id__in=[uid for uid, _ in candidates], status__in=OPEN_STATUSES)
        .values('assignee_id').annotate(n=Count('task_id')).values_list('assignee_id', 'n')
    )
    return choose_assignee(candidates, counts)


def assign(task: Task, user_id, method: str, by=None) -> bool:
    """Set the assignee and log it in task_assignments. False (and no log) when nothing changes."""
    previous = task.assignee_id
    if previous == user_id:
        return False
    task.assignee_id = user_id
    task.save(update_fields=['assignee', 'updated_at'])
    TaskAssignment.objects.create(task=task, from_user_id=previous, to_user_id=user_id, method=method, assigned_by=by)
    return True


def update_task(task: Task, changes: dict) -> Task:
    """K3: status / priority / due_date. completed_at follows the status: set when it becomes done, cleared when it leaves done."""
    for name, value in changes.items():
        setattr(task, name, value)
    if 'status' in changes:
        if task.status == Task.Status.DONE:
            task.completed_at = task.completed_at or timezone.now()
        else:
            task.completed_at = None
    task.save()
    return task


def generate_tasks(scan) -> tuple[list[Task], list[Task]]:
    """K2: one task per issue of a filed, finished scan, auto-assigned by role_rules. Returns (created, existing).

    An issue whose fingerprint already has a task in the project gets no new task (UQ_task_fingerprint):
    calling this twice, or for a later scan of the same page, attaches to the existing task.
    """
    if scan.version_id is None:
        raise TaskError('프로젝트에 분류된 검사에서만 할 일을 만들 수 있어요.')
    if scan.status != 'done':
        raise TaskError('검사가 끝난 뒤에 할 일을 만들 수 있어요.')
    project = scan.version.project
    rules = role_rules()
    created, existing = [], []
    with transaction.atomic():
        for issue in scan.issues.order_by('issue_no'):
            task = None
            if issue.fingerprint:
                task = Task.objects.filter(project=project, issue_fingerprint=issue.fingerprint).first()
            if task is not None:
                existing.append(task)
                continue
            work_role = rules.get(issue.category) or rules.get(FALLBACK_CATEGORY)
            try:
                with transaction.atomic():
                    task = Task.objects.create(
                        project=project, source_issue=issue, issue_fingerprint=issue.fingerprint or None, title=issue.title,
                        description=issue.description, priority=priority_for(issue.severity), work_role=work_role,
                    )
            except IntegrityError:  # another request created it in the meantime
                existing.append(Task.objects.get(project=project, issue_fingerprint=issue.fingerprint))
                continue
            assignee = pick_assignee(project.team_id, work_role) if work_role else None
            if assignee is not None:
                assign(task, assignee, TaskAssignment.Method.AUTO)
            created.append(task)
    return created, existing


def on_scan_completed(sender, scan, **kwargs):
    """scans.signals.scan_completed receiver: a filed scan gets its tasks as soon as it is done.
    An unfiled scan has no project yet; after filing it (P5) the client calls K2."""
    if scan.version_id is not None:
        generate_tasks(scan)
