from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from notifications.services import notify
from scans.views import get_scan_or_403
from teams.models import TeamMember
from teams.permissions import get_project_or_403, require_project, require_team_member
from .models import TASK_STATUSES, Task, TaskTransferRequest
from .services import assign, generate_tasks, set_status


class TaskSerializer(serializers.ModelSerializer):
    class Meta:
        model = Task
        fields = ['id', 'project', 'source_issue', 'issue_fingerprint', 'title', 'description', 'status', 'priority',
                  'work_role', 'assignee', 'created_by', 'due_date', 'completed_at', 'created_at', 'updated_at']
        read_only_fields = ['project', 'source_issue', 'issue_fingerprint', 'work_role', 'assignee', 'created_by',
                            'completed_at', 'created_at', 'updated_at']


class TransferSerializer(serializers.ModelSerializer):
    class Meta:
        model = TaskTransferRequest
        fields = ['id', 'task', 'swap_task', 'requester', 'target_user', 'message', 'status', 'created_at', 'responded_at']


def get_task_or_403(user, task_id):
    task = get_object_or_404(Task.objects.select_related('project'), pk=task_id)
    require_project(user, task.project)
    return task


def is_team_member(team_id, user_id):
    return TeamMember.objects.filter(team_id=team_id, user_id=user_id).exists()


class ProjectTasks(APIView):
    """K1 GET /api/projects/{project_id}/tasks/?status=&assignee_id=&work_role="""

    def get(self, request, project_id):
        project = get_project_or_403(request.user, project_id)
        qs = project.tasks.all()
        for param, field in [('status', 'status'), ('assignee_id', 'assignee_id'), ('work_role', 'work_role')]:
            if request.query_params.get(param):
                qs = qs.filter(**{field: request.query_params[param]})
        return Response(TaskSerializer(qs, many=True).data)


class ScanTasks(APIView):
    """K2 POST /api/scans/{scan_id}/tasks/: generate + auto-assign (idempotent by fingerprint)"""

    def post(self, request, scan_id):
        scan = get_scan_or_403(request.user, scan_id)
        if scan.project is None:
            return Response({'detail': 'file the scan into a project first'}, status=400)
        if scan.status != 'done':
            return Response({'detail': f'scan is {scan.status}'}, status=400)
        created, linked = generate_tasks(scan, actor=request.user)
        return Response({'created': TaskSerializer(created, many=True).data,
                         'linked': [t.id for t in linked]}, status=201)


class TaskDetail(APIView):
    """K3 GET/PATCH /api/tasks/{task_id}/ (status, priority, due_date, title, description)"""

    def get(self, request, task_id):
        task = get_task_or_403(request.user, task_id)
        history = list(task.assignments.values('from_user', 'to_user', 'method', 'assigned_by', 'created_at'))
        return Response({**TaskSerializer(task).data, 'assignments': history})

    def patch(self, request, task_id):
        task = get_task_or_403(request.user, task_id)
        status = request.data.get('status')
        if status is not None and status not in TASK_STATUSES:
            return Response({'detail': f'status must be one of {TASK_STATUSES}'}, status=400)
        ser = TaskSerializer(task, data={k: v for k, v in request.data.items() if k != 'status'}, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save()
        if status is not None and status != task.status:
            set_status(task, status, request.user)
        return Response(TaskSerializer(task).data)


class TaskAssign(APIView):
    """K4 POST /api/tasks/{task_id}/assign/ {user_id|null} (team owner/admin)"""

    def post(self, request, task_id):
        task = get_task_or_403(request.user, task_id)
        require_team_member(request.user, task.project.team, roles=['owner', 'admin'])
        user_id = request.data.get('user_id')
        user = None
        if user_id is not None:
            member = get_object_or_404(TeamMember.objects.select_related('user'), team=task.project.team, user_id=user_id)
            user = member.user
        assign(task, user, 'manual', by=request.user)
        return Response(TaskSerializer(task).data)


class TaskTransferCreate(APIView):
    """K5 POST /api/tasks/{task_id}/transfer-requests/ {target_user_id, swap_task_id?, message?}"""

    def post(self, request, task_id):
        task = get_task_or_403(request.user, task_id)
        if task.assignee_id != request.user.id:
            raise PermissionDenied('only the current assignee can hand this task over')
        target_id = request.data.get('target_user_id')
        if not target_id or int(target_id) == request.user.id or not is_team_member(task.project.team_id, target_id):
            return Response({'detail': 'target_user_id must be another member of this team'}, status=400)
        swap = None
        if request.data.get('swap_task_id'):
            swap = get_object_or_404(Task, pk=request.data['swap_task_id'])
            if swap.assignee_id != int(target_id) or swap.project.team_id != task.project.team_id:
                return Response({'detail': 'swap_task must be assigned to the target in the same team'}, status=400)
        if task.transfer_requests.filter(status='pending').exists():
            return Response({'detail': 'a request for this task is already pending'}, status=400)
        tr = TaskTransferRequest.objects.create(task=task, swap_task=swap, requester=request.user,
                                                target_user_id=target_id, message=request.data.get('message'))
        notify(tr.target_user, 'transfer_request', actor=request.user, request=tr)
        return Response(TransferSerializer(tr).data, status=201)


class TaskTransferRespond(APIView):
    """K6 POST /api/transfer-requests/{request_id}/accept/ or /reject/"""

    @transaction.atomic
    def post(self, request, request_id, action):
        if action not in ('accept', 'reject'):
            return Response({'detail': 'action must be accept or reject'}, status=404)
        tr = get_object_or_404(TaskTransferRequest.objects.select_for_update().select_related('task', 'swap_task'),
                               pk=request_id)
        if tr.target_user_id != request.user.id:
            raise PermissionDenied('only the target can respond')
        if tr.status != 'pending':
            return Response({'detail': f'request is {tr.status}'}, status=400)
        if action == 'accept':
            if tr.task.assignee_id != tr.requester_id or (tr.swap_task and tr.swap_task.assignee_id != tr.target_user_id):
                return Response({'detail': 'assignees changed since the request; ask again'}, status=409)
            method = 'swap' if tr.swap_task else 'transfer'
            assign(tr.task, request.user, method, by=request.user)
            if tr.swap_task:
                assign(tr.swap_task, tr.requester, method, by=request.user)
            tr.status = 'accepted'
        else:
            tr.status = 'rejected'
        tr.responded_at = timezone.now()
        tr.save(update_fields=['status', 'responded_at'])
        return Response(TransferSerializer(tr).data)
