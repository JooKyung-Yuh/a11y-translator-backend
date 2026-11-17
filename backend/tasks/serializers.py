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


class TaskUpdateSerializer(serializers.ModelSerializer):
    """K3: only status, priority and due_date change here (the assignee changes through K4 / K5 / K6)."""

    class Meta:
        model = Task
        fields = ['status', 'priority', 'due_date']
        extra_kwargs = {name: {'required': False} for name in fields}

    def validate(self, attrs):
        unknown = sorted(set(self.initial_data) - set(self.Meta.fields))
        if unknown:
            raise serializers.ValidationError(f'여기서는 바꿀 수 없는 값이에요: {", ".join(unknown)}')
        if not attrs:
            raise serializers.ValidationError('바꿀 값(status, priority, due_date)을 보내 주세요.')
        return attrs
