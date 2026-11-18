"""Task generation and assignment rules."""
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from notifications.services import notify
from teams.models import TeamMember
from .models import OPEN_STATUSES, RoleRule, Task, TaskAssignment

PRIORITY_BY_SEVERITY = {'critical': 'high', 'serious': 'high', 'moderate': 'normal', 'minor': 'low'}


def pick_assignee(team_id, work_role):
    """Team member with this work_role and the fewest open tasks in the team; tie -> earliest joined_at."""
    if not work_role:
        return None
    member = (
        TeamMember.objects.filter(team_id=team_id, work_role=work_role)
        .annotate(open_tasks=Count('user__assigned_tasks', filter=Q(
            user__assigned_tasks__status__in=OPEN_STATUSES, user__assigned_tasks__project__team_id=team_id)))
        .order_by('open_tasks', 'joined_at', 'id')
        .select_related('user')
        .first()
    )
    return member.user if member else None


def assign(task, user, method, by=None):
    """Change the assignee, log it, tell the new assignee."""
    previous = task.assignee
    task.assignee = user
    task.save(update_fields=['assignee', 'updated_at'])
    TaskAssignment.objects.create(task=task, from_user=previous, to_user=user, method=method, assigned_by=by)
    if user is not None:
        notify(user, 'assigned', actor=by, task=task)
    return task


@transaction.atomic
def generate_tasks(scan, actor=None):
    """One task per issue fingerprint per project; re-scans re-link existing tasks instead of duplicating."""
    project = scan.project
    if project is None:
        return [], []
    rules = dict(RoleRule.objects.values_list('category', 'work_role'))
    created, linked = [], []
    for issue in scan.issues.all():
        existing = Task.objects.filter(project=project, issue_fingerprint=issue.fingerprint).first()
        if existing:
            existing.source_issue = issue
            if existing.status == 'done':  # problem came back
                existing.status, existing.completed_at = 'todo', None
            existing.save(update_fields=['source_issue', 'status', 'completed_at', 'updated_at'])
            linked.append(existing)
            continue
        work_role = rules.get(issue.category, rules.get('other'))
        task = Task.objects.create(
            project=project, source_issue=issue, issue_fingerprint=issue.fingerprint,
            title=issue.title, description=issue.description, work_role=work_role,
            priority=PRIORITY_BY_SEVERITY.get(issue.severity, 'normal'), created_by=actor,
        )
        assign(task, pick_assignee(project.team_id, work_role), 'auto', by=None)
        created.append(task)
    return created, linked


def set_status(task, status, by):
    task.status = status
    task.completed_at = timezone.now() if status == 'done' else None
    task.save(update_fields=['status', 'completed_at', 'updated_at'])
    if status == 'done' and task.source_issue_id:
        notify(task.source_issue.scan.scanned_by, 'resolved', actor=by, task=task)
    return task
