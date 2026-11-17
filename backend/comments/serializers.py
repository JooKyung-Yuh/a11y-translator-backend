from rest_framework import serializers

from scans.models import Issue
from tasks.models import Task

from .models import Comment

COMMENT_FIELDS = ['comment_id', 'scan_id', 'issue_id', 'task_id', 'parent_comment_id', 'author_id', 'author_name', 'body',
                  'pin_x', 'pin_y', 'resolved', 'resolved_by', 'resolved_at', 'created_at', 'mentions']
BODY_MAX = 5000


def check_pin(scan, pin_x, pin_y) -> None:
    """Both or neither, and inside the scanned page (viewport_width x page_height)."""
    if (pin_x is None) != (pin_y is None):
        raise serializers.ValidationError('pin_x 와 pin_y 는 함께 보내야 해요.')
    if pin_x is not None and (pin_x > scan.viewport_width or (scan.page_height and pin_y > scan.page_height)):
        raise serializers.ValidationError('핀이 검사 화면 밖에 있어요.')


class CommentSerializer(serializers.ModelSerializer):
    scan_id = serializers.IntegerField(read_only=True)
    issue_id = serializers.IntegerField(read_only=True)
    task_id = serializers.IntegerField(read_only=True)
    parent_comment_id = serializers.IntegerField(source='parent_id', read_only=True)
    author_id = serializers.IntegerField(read_only=True)
    author_name = serializers.CharField(source='author.name', read_only=True)
    resolved = serializers.SerializerMethodField(help_text="the thread's state (a reply shows its first comment's)")
    resolved_by = serializers.IntegerField(source='resolved_by_id', read_only=True)
    mentions = serializers.SerializerMethodField(help_text='mentioned user ids')

    class Meta:
        model = Comment
        fields = COMMENT_FIELDS
        read_only_fields = COMMENT_FIELDS

    def get_resolved(self, comment) -> bool:
        return (comment.parent or comment).resolved_at is not None

    def get_mentions(self, comment) -> list:
        return sorted(m.mentioned_user_id for m in comment.mentions.all())


class CommentCreateSerializer(serializers.Serializer):
    """C2. A first comment may carry a free pin (pin_x + pin_y), an issue and/or a task of this scan.
    A reply (parent_comment_id) has no pin and stays on its thread's issue / task; a reply to a reply joins the same thread."""

    body = serializers.CharField(max_length=BODY_MAX)
    issue_id = serializers.IntegerField(required=False, allow_null=True)
    task_id = serializers.IntegerField(required=False, allow_null=True)
    parent_comment_id = serializers.IntegerField(required=False, allow_null=True)
    pin_x = serializers.IntegerField(required=False, allow_null=True, min_value=0)
    pin_y = serializers.IntegerField(required=False, allow_null=True, min_value=0)

    def validate(self, attrs):
        scan = self.context['scan']
        issue_id, task_id, parent_id = attrs.get('issue_id'), attrs.get('task_id'), attrs.get('parent_comment_id')
        errors = {}
        if issue_id is not None and not Issue.objects.filter(pk=issue_id, scan=scan).exists():
            errors['issue_id'] = ['이 검사의 이슈가 아니에요.']
        if task_id is not None and not (scan.version_id and Task.objects.filter(pk=task_id, project_id=scan.version.project_id).exists()):
            errors['task_id'] = ['이 검사가 속한 프로젝트의 할 일이 아니에요.']
        parent = None
        if parent_id is not None:
            parent = Comment.objects.filter(pk=parent_id, scan=scan).select_related('parent').first()
            if parent is None:
                errors['parent_comment_id'] = ['이 검사의 코멘트가 아니에요.']
        if errors:
            raise serializers.ValidationError(errors)

        pin_x, pin_y = attrs.get('pin_x'), attrs.get('pin_y')
        check_pin(scan, pin_x, pin_y)

        if parent is not None:
            root = parent.parent or parent
            if pin_x is not None:
                raise serializers.ValidationError('답글에는 핀을 꽂을 수 없어요.')
            if issue_id not in (None, root.issue_id) or task_id not in (None, root.task_id):
                raise serializers.ValidationError('답글은 원래 코멘트와 같은 이슈·할 일에 달려요.')
            issue_id, task_id, parent = root.issue_id, root.task_id, root
        return {'body': attrs['body'], 'issue_id': issue_id, 'task_id': task_id, 'parent': parent, 'pin_x': pin_x, 'pin_y': pin_y}


class CommentUpdateSerializer(serializers.Serializer):
    """C3: the author edits the body and / or moves the pin (first comments only; send pin_x and pin_y together)."""

    FIELDS = ('body', 'pin_x', 'pin_y')
    body = serializers.CharField(max_length=BODY_MAX, required=False)
    pin_x = serializers.IntegerField(required=False, allow_null=True, min_value=0)
    pin_y = serializers.IntegerField(required=False, allow_null=True, min_value=0)

    def validate(self, attrs):
        unknown = sorted(set(self.initial_data) - set(self.FIELDS))
        if unknown:
            raise serializers.ValidationError(f'여기서는 바꿀 수 없는 값이에요: {", ".join(unknown)}')
        if not attrs:
            raise serializers.ValidationError('바꿀 값(body, pin_x, pin_y)을 보내 주세요.')
        if 'pin_x' in attrs or 'pin_y' in attrs:
            if ('pin_x' in attrs) != ('pin_y' in attrs):
                raise serializers.ValidationError('pin_x 와 pin_y 는 함께 보내야 해요.')
            if self.instance.parent_id is not None:
                raise serializers.ValidationError('답글에는 핀을 꽂을 수 없어요.')
            check_pin(self.instance.scan, attrs['pin_x'], attrs['pin_y'])
        return attrs


class ResolveSerializer(serializers.Serializer):
    """C5"""

    resolved = serializers.BooleanField(default=True)
