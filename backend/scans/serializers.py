from django.db.models import Count
from django.urls import reverse
from rest_framework import serializers

from projects.common import clean_url
from projects.models import ProjectPage, ProjectVersion

from .models import Issue, IssueElement, IssueSuggestion, Scan
from .rules import CATEGORIES, SEVERITY_ORDER
from .services import InvalidScanRequest, check_filing_target, linked_task
from .urlguard import BlockedUrl, check_url


class ScanSerializer(serializers.ModelSerializer):
    """Scan columns as in docs/db/schema.sql (ids as integers, user links as ids)."""

    version_id = serializers.IntegerField(read_only=True)
    page_id = serializers.IntegerField(read_only=True)
    scanned_by = serializers.IntegerField(source='scanned_by_id', read_only=True)
    screenshot_url = serializers.SerializerMethodField()

    class Meta:
        model = Scan
        fields = ['scan_id', 'version_id', 'page_id', 'target_url', 'status', 'scanned_by', 'wcag_standard',
                  'viewport_width', 'page_height', 'screenshot_url', 'error_message', 'scanned_at', 'filed_at']
        read_only_fields = fields

    def get_screenshot_url(self, scan):
        """The column holds an internal storage path; clients get the S5 URL (None while there is no capture)."""
        return reverse('scan-screenshot', args=[scan.pk]) if scan.screenshot_url else None


class FilingTargetSerializer(serializers.Serializer):
    """version_id + page_id as sent by the client; `validate` turns them into the objects (`version`, `page`)."""

    version_id = serializers.IntegerField(required=False, allow_null=True)
    page_id = serializers.IntegerField(required=False, allow_null=True)
    require_target = False  # P5 needs both ids, S1 may omit both

    def validate(self, attrs):
        version = page = None
        if attrs.get('version_id') is not None:
            version = ProjectVersion.objects.select_related('project').filter(pk=attrs['version_id']).first()
            if version is None:
                raise serializers.ValidationError({'version_id': ['존재하지 않는 버전이에요.']})
        if attrs.get('page_id') is not None:
            page = ProjectPage.objects.filter(pk=attrs['page_id']).first()
            if page is None:
                raise serializers.ValidationError({'page_id': ['존재하지 않는 페이지예요.']})
        try:
            if self.require_target and version is None and page is None:
                raise InvalidScanRequest('version_id 와 page_id 를 모두 보내야 해요.')
            check_filing_target(version, page)  # both or neither, same project
        except InvalidScanRequest as e:
            raise serializers.ValidationError(str(e)) from None
        attrs['version'], attrs['page'] = version, page
        return attrs


class ScanCreateSerializer(FilingTargetSerializer):
    """S1 body: target_url (+ optional version_id and page_id together)."""

    target_url = serializers.CharField(max_length=2000)

    def validate_target_url(self, value):
        url = clean_url(value)
        try:
            check_url(url)  # early answer; the worker's egress proxy enforces it again for every request
        except BlockedUrl as e:
            raise serializers.ValidationError(str(e)) from None
        return url


class ScanFileSerializer(FilingTargetSerializer):
    """P5 body: version_id and page_id of the project the scan moves into (both required)."""

    require_target = True


class ScanDetailSerializer(ScanSerializer):
    """S2: the scan plus an overall summary of its issues (computed, nothing extra is stored)."""

    summary = serializers.SerializerMethodField()

    class Meta(ScanSerializer.Meta):
        fields = [*ScanSerializer.Meta.fields, 'summary']
        read_only_fields = fields

    def get_summary(self, scan):
        by_severity = dict(scan.issues.values_list('severity').annotate(n=Count('pk')))
        by_category = dict(scan.issues.values_list('category').annotate(n=Count('pk')))
        return {
            'issue_count': sum(by_severity.values()),
            'by_severity': {k: by_severity.get(k, 0) for k in SEVERITY_ORDER},
            'by_category': {k: by_category.get(k, 0) for k in CATEGORIES},
        }


class IssueSerializer(serializers.ModelSerializer):
    """S3 list item. `element_count` is annotated by the view."""

    scan_id = serializers.IntegerField(read_only=True)
    element_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Issue
        fields = ['issue_id', 'scan_id', 'issue_no', 'rule_id', 'category', 'wcag_criterion', 'severity',
                  'title', 'description', 'fingerprint', 'created_at', 'element_count']
        read_only_fields = fields


class IssueElementSerializer(serializers.ModelSerializer):
    class Meta:
        model = IssueElement
        fields = ['element_id', 'pin_no', 'css_selector', 'html_snippet', 'bbox_x', 'bbox_y', 'bbox_width', 'bbox_height']
        read_only_fields = fields


class IssueSuggestionSerializer(serializers.ModelSerializer):
    class Meta:
        model = IssueSuggestion
        fields = ['suggestion_id', 'role', 'content', 'code_snippet', 'extra_data', 'created_at']
        read_only_fields = fields


class IssueDetailSerializer(IssueSerializer):
    """S4: the issue with its elements, role-based suggestions and the linked task (C's, or null)."""

    elements = IssueElementSerializer(many=True, read_only=True)
    suggestions = IssueSuggestionSerializer(many=True, read_only=True)
    task = serializers.SerializerMethodField()

    class Meta(IssueSerializer.Meta):
        fields = [*IssueSerializer.Meta.fields, 'elements', 'suggestions', 'task']
        read_only_fields = fields

    def get_task(self, issue):
        task = linked_task(self.context['scan'], issue)
        if task is None:
            return None
        return {'task_id': task.pk, 'status': getattr(task, 'status', None),
                'priority': getattr(task, 'priority', None), 'assignee_id': getattr(task, 'assignee_id', None)}
