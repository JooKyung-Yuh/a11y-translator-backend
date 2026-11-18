from django.db import transaction
from django.db.models import Max
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from scans.models import Scan
from teams.models import Team
from teams.permissions import get_project_or_403, require_project, require_team_member
from .models import Project, ProjectPage, ProjectVersion


class VersionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProjectVersion
        fields = ['id', 'version_no', 'created_by', 'created_at']


class PageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProjectPage
        fields = ['id', 'url', 'title', 'created_at']


class ProjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = Project
        fields = ['id', 'team', 'name', 'base_url', 'created_by', 'created_at']
        read_only_fields = ['team', 'created_by', 'created_at']


class TeamProjects(APIView):
    """P1 GET/POST /api/teams/{team_id}/projects/"""

    def get(self, request, team_id):
        team = get_object_or_404(Team, pk=team_id)
        require_team_member(request.user, team)
        return Response(ProjectSerializer(team.projects.order_by('id'), many=True).data)

    def post(self, request, team_id):
        team = get_object_or_404(Team, pk=team_id)
        require_team_member(request.user, team)
        ser = ProjectSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        project = ser.save(team=team, created_by=request.user)
        return Response(ProjectSerializer(project).data, status=201)


class ProjectDetail(APIView):
    """P2 GET /api/projects/{project_id}/ with pages, versions, latest scans"""

    def get(self, request, project_id):
        project = get_project_or_403(request.user, project_id)
        latest = Scan.objects.filter(version__project=project).order_by('-id')[:10]
        return Response({
            **ProjectSerializer(project).data,
            'versions': VersionSerializer(project.versions.order_by('version_no'), many=True).data,
            'pages': PageSerializer(project.pages.order_by('id'), many=True).data,
            'latest_scans': [{'id': s.id, 'page': s.page_id, 'version': s.version_id, 'status': s.status,
                              'scanned_at': s.scanned_at} for s in latest],
        })


class ProjectVersions(APIView):
    """P3 POST /api/projects/{project_id}/versions/ (next version_no)"""

    @transaction.atomic
    def post(self, request, project_id):
        project = get_project_or_403(request.user, project_id)
        Project.objects.select_for_update().get(pk=project.pk)  # serialize version numbering
        nxt = (project.versions.aggregate(m=Max('version_no'))['m'] or 0) + 1
        v = ProjectVersion.objects.create(project=project, version_no=nxt, created_by=request.user)
        return Response(VersionSerializer(v).data, status=201)


class ProjectPages(APIView):
    """P4 POST /api/projects/{project_id}/pages/ {url, title?}"""

    def post(self, request, project_id):
        project = get_project_or_403(request.user, project_id)
        ser = PageSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        if project.pages.filter(url=ser.validated_data['url']).exists():
            return Response({'detail': 'page already registered'}, status=400)
        page = ser.save(project=project)
        return Response(PageSerializer(page).data, status=201)


class ScanFile(APIView):
    """P5 POST /api/scans/{scan_id}/file/ {version_id, page_id}: move an unfiled scan into a project"""

    def post(self, request, scan_id):
        scan = get_object_or_404(Scan, pk=scan_id, scanned_by=request.user, version__isnull=True)
        version = get_object_or_404(ProjectVersion, pk=request.data.get('version_id'))
        page = get_object_or_404(ProjectPage, pk=request.data.get('page_id'))
        if version.project_id != page.project_id:
            return Response({'detail': 'version and page belong to different projects'}, status=400)
        require_project(request.user, version.project)
        scan.version, scan.page, scan.filed_at = version, page, timezone.now()
        scan.save(update_fields=['version', 'page', 'filed_at'])
        return Response({'id': scan.id, 'version': version.id, 'page': page.id, 'filed_at': scan.filed_at})
