from django.db.models import Count, Prefetch
from django.shortcuts import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import IssueElement, IssueSuggestion
from .permissions import get_scan_for
from .serializers import IssueDetailSerializer, IssueSerializer, ScanDetailSerializer

ISSUE_FILTERS = ('severity', 'category', 'rule_id')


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
