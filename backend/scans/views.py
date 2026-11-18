from django.db.models import Count, Prefetch
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.negotiation import BaseContentNegotiation
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from teams.permissions import can_access_project  # provided by A (A-04)

from projects.common import Conflict

from .models import IssueElement, IssueSuggestion, Scan
from .permissions import get_scan_for
from .serializers import (IssueDetailSerializer, IssueSerializer, ScanCreateSerializer, ScanDetailSerializer, ScanFileSerializer,
                          ScanSerializer)
from .services import InvalidScanRequest, create_scan, file_scan
from .storage import resolve

ISSUE_FILTERS = ('severity', 'category', 'rule_id')


class ScanList(APIView):
    """S1  POST /api/scans/  -- queue a scan of a URL (optionally straight into a project: version_id + page_id).
    Returns at once with status "queued"; the worker (manage.py run_scan_worker) does the scanning.
    S6  GET /api/scans/?unfiled=true  -- the current user's scans that are not in a project yet (inbox), newest first."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        if request.query_params.get('unfiled') != 'true':
            raise ValidationError({'unfiled': ['unfiled=true 로만 조회할 수 있어요.']})
        scans = Scan.objects.filter(scanned_by=request.user, version__isnull=True).order_by('-scanned_at', '-scan_id')
        return Response(ScanSerializer(scans, many=True).data)

    def post(self, request):
        serializer = ScanCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if data['version'] is not None and not can_access_project(request.user, data['version'].project):
            raise PermissionDenied()
        scan = create_scan(request.user, data['target_url'], data['version'], data['page'])
        return Response(ScanSerializer(scan).data, status=status.HTTP_201_CREATED)


def scan_issues(scan):
    return scan.issues.annotate(element_count=Count('elements'))


class ScanDetail(APIView):
    """S2  GET /api/scans/<scan_id>/  -- status and an overall summary"""

    permission_classes = [IsAuthenticated]

    def get(self, request, scan_id):
        return Response(ScanDetailSerializer(get_scan_for(request.user, scan_id)).data)


class ScanIssueList(APIView):
    """S3  GET /api/scans/<scan_id>/issues/?severity=&category=&rule_id=  -- plain list, no pagination"""

    permission_classes = [IsAuthenticated]

    def get(self, request, scan_id):
        issues = scan_issues(get_scan_for(request.user, scan_id)).order_by('issue_no')
        for name in ISSUE_FILTERS:
            value = request.query_params.get(name)
            if value:
                issues = issues.filter(**{name: value})
        return Response(IssueSerializer(issues, many=True).data)


class ScanIssueDetail(APIView):
    """S4  GET /api/scans/<scan_id>/issues/<issue_id>/  -- elements, role-based suggestions, linked task"""

    permission_classes = [IsAuthenticated]

    def get(self, request, scan_id, issue_id):
        scan = get_scan_for(request.user, scan_id)
        issues = scan_issues(scan).prefetch_related(
            Prefetch('elements', queryset=IssueElement.objects.order_by('pin_no')),
            Prefetch('suggestions', queryset=IssueSuggestion.objects.order_by('suggestion_id')),
        )
        issue = get_object_or_404(issues, pk=issue_id)
        return Response(IssueDetailSerializer(issue, context={'scan': scan}).data)


class IgnoreClientContentNegotiation(BaseContentNegotiation):
    """The answer is an image whatever `Accept` says (an <img> tag or `Accept: image/png` must not get 406);
    errors are still rendered as JSON."""

    def select_parser(self, request, parsers):
        return parsers[0]

    def select_renderer(self, request, renderers, format_suffix=None):
        return renderers[0], renderers[0].media_type


class ScanScreenshot(APIView):
    """S5  GET /api/scans/<scan_id>/screenshot/  -- the capture taken at scan time (PNG), same access as the scan"""

    permission_classes = [IsAuthenticated]
    content_negotiation_class = IgnoreClientContentNegotiation

    def get(self, request, scan_id):
        scan = get_scan_for(request.user, scan_id)
        path = resolve(scan.screenshot_url) if scan.screenshot_url else None
        if path is None or not path.is_file():
            raise NotFound('스크린샷이 없어요.')
        response = FileResponse(path.open('rb'), content_type='image/png')
        response['Cache-Control'] = 'private, max-age=3600'  # a scan's capture never changes
        return response


class ScanFile(APIView):
    """P5  POST /api/scans/<scan_id>/file/  -- move an unfiled scan into a project (version_id + page_id)."""

    permission_classes = [IsAuthenticated]

    def post(self, request, scan_id):
        scan = get_scan_for(request.user, scan_id)  # an unfiled scan is only reachable by the one who ran it
        if scan.version_id is not None:
            raise Conflict('이미 프로젝트에 분류된 검사예요.')
        serializer = ScanFileSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        version, page = serializer.validated_data['version'], serializer.validated_data['page']
        if not can_access_project(request.user, version.project):
            raise PermissionDenied()
        try:
            moved = file_scan(scan, version, page)
        except InvalidScanRequest as e:
            raise ValidationError(str(e)) from None
        if not moved:  # someone filed it between our check and the update
            raise Conflict('이미 프로젝트에 분류된 검사예요.')
        return Response(ScanSerializer(scan).data)
