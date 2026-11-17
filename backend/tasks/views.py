from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from projects.common import get_project_for
from scans.permissions import get_scan_for

from projects.common import Conflict

from . import team
from .models import Task, TaskTransferRequest
from .permissions import get_task_for
from .serializers import (AssignSerializer, TaskSerializer, TaskUpdateSerializer, TransferRequestCreateSerializer,
                          TransferRequestSerializer)
from .services import (TaskConflict, TaskError, TaskForbidden, generate_tasks, reassign, request_transfer, respond_transfer,
                       update_task)


def to_api_error(e: TaskError):
    """TaskError -> 400, TaskForbidden -> 403, TaskConflict -> 409 (same messages)."""
    if isinstance(e, TaskForbidden):
        return PermissionDenied(str(e))
    if isinstance(e, TaskConflict):
        return Conflict(str(e))
    return ValidationError(str(e))


class ProjectTasks(APIView):
    """K1  GET /api/projects/<project_id>/tasks/?status=&assignee_id=&work_role=  -- checklist / board, plain list.
    assignee_id=none lists the unassigned ones."""

    permission_classes = [IsAuthenticated]

    def get(self, request, project_id):
        project = get_project_for(request.user, project_id)
        tasks = project.tasks.order_by('task_id')
        params = request.query_params
        if params.get('status'):
            if params['status'] not in Task.Status.values:
                raise ValidationError({'status': [f'{", ".join(Task.Status.values)} 중 하나여야 해요.']})
            tasks = tasks.filter(status=params['status'])
        if params.get('assignee_id'):
            value = params['assignee_id']
            if value == 'none':
                tasks = tasks.filter(assignee__isnull=True)
            elif value.isdigit():
                tasks = tasks.filter(assignee_id=int(value))
            else:
                raise ValidationError({'assignee_id': ['사용자 id 또는 none 이어야 해요.']})
        if params.get('work_role'):
            tasks = tasks.filter(work_role=params['work_role'])
        return Response(TaskSerializer(tasks, many=True).data)


class TaskDetail(APIView):
    """GET   /api/tasks/<task_id>/
    K3  PATCH /api/tasks/<task_id>/  -- status (todo / in_progress / in_review / done), priority, due_date"""

    permission_classes = [IsAuthenticated]

    def get(self, request, task_id):
        return Response(TaskSerializer(get_task_for(request.user, task_id)).data)

    def patch(self, request, task_id):
        task = get_task_for(request.user, task_id)
        serializer = TaskUpdateSerializer(task, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        return Response(TaskSerializer(update_task(task, serializer.validated_data)).data)


class ScanTasks(APIView):
    """K2  POST /api/scans/<scan_id>/tasks/  -- tasks from the scan's issues, auto-assigned (no duplicates per fingerprint).
    Filed scans get this automatically when they finish; call it after filing an unfiled scan (P5)."""

    permission_classes = [IsAuthenticated]

    def post(self, request, scan_id):
        scan = get_scan_for(request.user, scan_id)
        try:
            created, existing = generate_tasks(scan)
        except TaskError as e:
            raise ValidationError(str(e)) from None
        data = {'created': TaskSerializer(created, many=True).data, 'existing': TaskSerializer(existing, many=True).data}
        return Response(data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class TaskAssign(APIView):
    """K4  POST /api/tasks/<task_id>/assign/  {"assignee_id": <user id> | null}  -- team owner / admin only.
    Logged in task_assignments (method manual); pending transfer requests on the task are cancelled."""

    permission_classes = [IsAuthenticated]

    def post(self, request, task_id):
        task = get_task_for(request.user, task_id)
        if not team.is_team_admin(request.user, task.project.team_id):
            raise PermissionDenied('팀 owner·admin 만 직접 배정할 수 있어요.')
        serializer = AssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            reassign(task, serializer.validated_data['assignee_id'], by=request.user)
        except TaskError as e:
            raise to_api_error(e) from None
        return Response(TaskSerializer(task).data)


class TaskTransferRequests(APIView):
    """K5  POST /api/tasks/<task_id>/transfer-requests/  {"target_user_id", "swap_task_id"?, "message"?}
    The task's assignee asks a teammate to take it (or to swap it for the teammate's swap_task)."""

    permission_classes = [IsAuthenticated]

    def post(self, request, task_id):
        task = get_task_for(request.user, task_id)
        serializer = TransferRequestCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            req = request_transfer(task, request.user, **serializer.validated_data)
        except TaskError as e:
            raise to_api_error(e) from None
        return Response(TransferRequestSerializer(req).data, status=status.HTTP_201_CREATED)


class TransferRequestRespond(APIView):
    """K6  POST /api/transfer-requests/<request_id>/accept/  |  .../reject/  -- only the asked teammate"""

    permission_classes = [IsAuthenticated]
    accept = None  # set per route

    def post(self, request, request_id):
        req = get_object_or_404(TaskTransferRequest, pk=request_id)
        try:
            req = respond_transfer(req, request.user, accept=self.accept)
        except TaskError as e:
            raise to_api_error(e) from None
        return Response(TransferRequestSerializer(req).data)
