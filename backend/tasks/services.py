"""Task rules: tasks from scan issues + auto-assignment (C-03) and every change of assignee."""
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.utils import timezone

from . import team
from .assign import OPEN_STATUSES, choose_assignee, priority_for
from .models import RoleRule, Task, TaskAssignment, TaskTransferRequest
from .notify import notify_later

FALLBACK_CATEGORY = 'other'  # role_rules row used for a category without its own row


class TaskError(ValueError):
    """Message is meant to be shown to the user as is (400)."""


class TaskForbidden(TaskError):
    """The user may see the task but not do this (403)."""


class TaskConflict(TaskError):
    """The state changed or the request was already answered (409)."""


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
    """Set the assignee, log it in task_assignments and notify the new assignee. False (and nothing else) when nothing changes."""
    previous = task.assignee_id
    if previous == user_id:
        return False
    task.assignee_id = user_id
    task.save(update_fields=['assignee', 'updated_at'])
    TaskAssignment.objects.create(task=task, from_user_id=previous, to_user_id=user_id, method=method, assigned_by=by)
    notify_later(user_id, 'assigned', actor=by, task=task)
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


def reopen_if_found_again(task: Task, scan) -> bool:
    """C-10: a task marked done whose problem shows up again in a scan taken after it was completed goes back to todo
    (assignee kept). A scan older than the completion (e.g. K2 called again on an old scan) changes nothing."""
    if task.status != Task.Status.DONE or task.completed_at is None or scan.scanned_at <= task.completed_at:
        return False
    task.status, task.completed_at = Task.Status.TODO, None
    task.save(update_fields=['status', 'completed_at', 'updated_at'])
    return True


def generate_tasks(scan) -> tuple[list[Task], list[Task]]:
    """K2: one task per issue of a filed, finished scan, auto-assigned by role_rules. Returns (created, existing).

    An issue whose fingerprint already has a task in the project gets no new task (UQ_task_fingerprint):
    calling this twice, or for a later scan of the same page, attaches to the existing task (C-10), which is
    reopened if it was done before this scan found the problem again.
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
                reopen_if_found_again(task, scan)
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


# --- reassigning, handing over and swapping (C-07) ----------------------------------------------


def cancel_pending_requests(*tasks, keep=None) -> None:
    """Pending transfer / swap requests that involve these tasks no longer make sense once their assignee changed."""
    ids = [t.pk for t in tasks if t is not None]
    pending = TaskTransferRequest.objects.filter(Q(task_id__in=ids) | Q(swap_task_id__in=ids), status=TaskTransferRequest.Status.PENDING)
    if keep is not None:
        pending = pending.exclude(pk=keep.pk)
    pending.update(status=TaskTransferRequest.Status.CANCELLED, responded_at=timezone.now())


def reassign(task: Task, user_id, by) -> bool:
    """K4: an owner / admin sets the assignee directly (None = unassigned). The caller checks the role."""
    if user_id is not None and not team.is_team_member(user_id, task.project.team_id):
        raise TaskError('같은 팀원에게만 맡길 수 있어요.')
    with transaction.atomic():
        changed = assign(task, user_id, TaskAssignment.Method.MANUAL, by=by)
        if changed:
            cancel_pending_requests(task)
    return changed


def request_transfer(task: Task, requester, target_user_id, swap_task_id=None, message=None) -> TaskTransferRequest:
    """K5: the assignee asks a teammate to take the task, or to swap it for one of the teammate's tasks."""
    team_id = task.project.team_id
    if task.assignee_id != requester.pk:
        raise TaskForbidden('내가 맡은 할 일만 넘기거나 바꿀 수 있어요.')
    if task.status == Task.Status.DONE:
        raise TaskError('끝난 할 일은 넘길 수 없어요.')
    if target_user_id == requester.pk:
        raise TaskError('다른 팀원을 골라 주세요.')
    if not team.is_team_member(target_user_id, team_id):
        raise TaskError('같은 팀원에게만 요청할 수 있어요.')
    swap_task = None
    if swap_task_id is not None:
        swap_task = Task.objects.filter(pk=swap_task_id, project__team_id=team_id).exclude(pk=task.pk).first()
        if swap_task is None:
            raise TaskError('같은 팀의 다른 할 일과만 바꿀 수 있어요.')
        if swap_task.assignee_id != target_user_id:
            raise TaskError('상대가 맡고 있는 할 일과만 바꿀 수 있어요.')
        if swap_task.status == Task.Status.DONE:
            raise TaskError('끝난 할 일과는 바꿀 수 없어요.')
    if TaskTransferRequest.objects.filter(task=task, status=TaskTransferRequest.Status.PENDING).exists():
        raise TaskConflict('이 할 일에는 이미 답을 기다리는 요청이 있어요.')
    req = TaskTransferRequest.objects.create(
        task=task, swap_task=swap_task, requester=requester, target_user_id=target_user_id, message=message or None,
    )
    notify_later(target_user_id, 'transfer_request', actor=requester, request=req)
    return req


def respond_transfer(req: TaskTransferRequest, user, accept: bool) -> TaskTransferRequest:
    """K6: only the asked teammate answers. Accepting moves the task (and the swap task the other way), logged as
    transfer / swap. If an assignee changed in the meantime the request is cancelled instead (409)."""
    if req.target_user_id != user.pk:
        raise TaskForbidden('요청을 받은 사람만 답할 수 있어요.')
    stale = False
    with transaction.atomic():
        req = TaskTransferRequest.objects.select_for_update().get(pk=req.pk)
        if req.status != TaskTransferRequest.Status.PENDING:
            raise TaskConflict('이미 처리된 요청이에요.')
        req.responded_at = timezone.now()
        if not accept:
            req.status = TaskTransferRequest.Status.REJECTED
            req.save(update_fields=['status', 'responded_at'])
            return req
        task = Task.objects.select_for_update().get(pk=req.task_id)
        swap_task = Task.objects.select_for_update().get(pk=req.swap_task_id) if req.swap_task_id else None
        stale = task.assignee_id != req.requester_id or (swap_task is not None and swap_task.assignee_id != req.target_user_id)
        if stale:
            req.status = TaskTransferRequest.Status.CANCELLED
        else:
            method = TaskAssignment.Method.SWAP if swap_task else TaskAssignment.Method.TRANSFER
            assign(task, req.target_user_id, method, by=user)
            if swap_task is not None:
                assign(swap_task, req.requester_id, method, by=user)
            cancel_pending_requests(task, swap_task, keep=req)
            req.status = TaskTransferRequest.Status.ACCEPTED
        req.save(update_fields=['status', 'responded_at'])
    if stale:
        raise TaskConflict('그사이 담당자가 바뀌어서 이 요청은 취소됐어요.')
    return req
