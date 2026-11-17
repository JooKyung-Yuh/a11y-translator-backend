from rest_framework import serializers

from .models import Task

TASK_FIELDS = ['task_id', 'project_id', 'source_issue_id', 'issue_fingerprint', 'title', 'description', 'status', 'priority',
               'work_role', 'assignee_id', 'created_by', 'due_date', 'completed_at', 'created_at', 'updated_at']


class TaskSerializer(serializers.ModelSerializer):
    project_id = serializers.IntegerField(read_only=True)
    source_issue_id = serializers.IntegerField(read_only=True)
    assignee_id = serializers.IntegerField(read_only=True)
    created_by = serializers.IntegerField(source='created_by_id', read_only=True)

    class Meta:
        model = Task
        fields = TASK_FIELDS
        read_only_fields = TASK_FIELDS
