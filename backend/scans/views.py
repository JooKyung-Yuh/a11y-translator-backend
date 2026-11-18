from django.conf import settings
from django.core.files.storage import default_storage
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import UserSettings
from projects.models import ProjectPage, ProjectVersion
from teams.permissions import require_project
from tasks.models import Task
from .models import Issue, Scan
from .runner import run_scan


def get_scan_or_403(user, scan_id):
    """Unfiled scans belong to whoever ran them; filed scans to the project's team."""
    scan = get_object_or_404(Scan.objects.select_related('version__project'), pk=scan_id)
    if scan.version_id is None:
        if scan.scanned_by_id != user.id:
            raise Http404
    else:
        require_project(user, scan.project)
    return scan


class ScanSerializer(serializers.ModelSerializer):
    summary = serializers.SerializerMethodField()

    class Meta:
        model = Scan
        fields = ['id', 'version', 'page', 'target_url', 'status', 'scanned_by', 'wcag_standard', 'viewport_width',
                  'page_height', 'error_message', 'scanned_at', 'filed_at', 'summary']

    def get_summary(self, scan):
        counts = {s: 0 for s in ['critical', 'serious', 'moderate', 'minor']}
        for sev in scan.issues.values_list('severity', flat=True):
            counts[sev] = counts.get(sev, 0) + 1
        return {'issues': sum(counts.values()), 'by_severity': counts}


class IssueSerializer(serializers.ModelSerializer):
    elements = serializers.SerializerMethodField()

    class Meta:
        model = Issue
        fields = ['id', 'issue_no', 'rule_id', 'category', 'wcag_criterion', 'severity', 'title', 'description',
                  'fingerprint', 'elements']

    def get_elements(self, issue):
        return list(issue.elements.values('pin_no', 'css_selector', 'bbox_x', 'bbox_y', 'bbox_width', 'bbox_height'))


class ScanList(APIView):
    """S1 POST /api/scans/ · S6 GET /api/scans/?unfiled=true"""

    def get(self, request):
        qs = Scan.objects.filter(scanned_by=request.user)
        if request.query_params.get('unfiled') == 'true':
            qs = qs.filter(version__isnull=True)
        return Response(ScanSerializer(qs.order_by('-id')[:50], many=True).data)

    def post(self, request):
        url = (request.data.get('target_url') or '').strip()
        if not url.startswith(('http://', 'https://')):
            return Response({'detail': 'target_url must start with http:// or https://'}, status=400)
        version = page = None
        if request.data.get('version_id') or request.data.get('page_id'):
            version = get_object_or_404(ProjectVersion, pk=request.data.get('version_id'))
            page = get_object_or_404(ProjectPage, pk=request.data.get('page_id'))
            if version.project_id != page.project_id:
                return Response({'detail': 'version and page belong to different projects'}, status=400)
            require_project(request.user, version.project)
        prefs, _ = UserSettings.objects.get_or_create(user=request.user)
        scan = Scan.objects.create(
            version=version, page=page, target_url=url, scanned_by=request.user,
            wcag_standard=request.data.get('wcag_standard') or prefs.wcag_standard,
            viewport_width=int(request.data.get('viewport_width') or 1440),
        )
        if settings.SCAN_SYNC:
            scan = run_scan(scan.id)
        return Response(ScanSerializer(scan).data, status=201)


class ScanDetail(APIView):
    """S2 GET /api/scans/{scan_id}/"""

    def get(self, request, scan_id):
        return Response(ScanSerializer(get_scan_or_403(request.user, scan_id)).data)


class ScanIssues(APIView):
    """S3 GET /api/scans/{scan_id}/issues/?severity=&category=&rule_id="""

    def get(self, request, scan_id):
        scan = get_scan_or_403(request.user, scan_id)
        qs = scan.issues.all()
        for f in ['severity', 'category', 'rule_id']:
            if request.query_params.get(f):
                qs = qs.filter(**{f: request.query_params[f]})
        return Response(IssueSerializer(qs.prefetch_related('elements'), many=True).data)


class IssueDetail(APIView):
    """S4 GET /api/scans/{scan_id}/issues/{issue_id}/ with suggestions + linked task"""

    def get(self, request, scan_id, issue_id):
        scan = get_scan_or_403(request.user, scan_id)
        issue = get_object_or_404(scan.issues, pk=issue_id)
        task = None
        if scan.project and issue.fingerprint:
            task = Task.objects.filter(project=scan.project, issue_fingerprint=issue.fingerprint).values(
                'id', 'status', 'assignee').first()
        return Response({
            **IssueSerializer(issue).data,
            'elements': list(issue.elements.values()),
            'suggestions': list(issue.suggestions.values('role', 'content', 'code_snippet', 'extra_data')),
            'task': task,
        })


class ScanScreenshot(APIView):
    """S5 GET /api/scans/{scan_id}/screenshot/ (PNG)"""

    def get(self, request, scan_id):
        scan = get_scan_or_403(request.user, scan_id)
        if not scan.screenshot_url or not default_storage.exists(scan.screenshot_url):
            raise Http404('no screenshot')
        return FileResponse(default_storage.open(scan.screenshot_url, 'rb'), content_type='image/png')
