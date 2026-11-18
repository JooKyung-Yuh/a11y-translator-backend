from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied
from teams.permissions import can_access_project  # provided by A (A-04)

from .models import Task


def get_task_for(user, task_id) -> Task:
    """404 when the task does not exist, 403 when the user may not open its project."""
    task = get_object_or_404(Task.objects.select_related('project'), pk=task_id)
    if not can_access_project(user, task.project):
        raise PermissionDenied()
    return task
