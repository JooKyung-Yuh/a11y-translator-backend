from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from teams.permissions import is_team_admin  # provided by A

from .common import ensure_team_member, get_project_for
from .models import Project
from .serializers import PageSerializer, ProjectDetailSerializer, ProjectSerializer, VersionSerializer
from .services import create_version, delete_project, register_page


class TeamProjects(APIView):
    """P1  GET / POST /api/teams/<team_id>/projects/"""

    permission_classes = [IsAuthenticated]

    def get(self, request, team_id):
        ensure_team_member(request.user, team_id)
        projects = Project.objects.filter(team_id=team_id).order_by('-updated_at', '-project_id')
        return Response(ProjectSerializer(projects, many=True).data)

    def post(self, request, team_id):
        ensure_team_member(request.user, team_id)
        serializer = ProjectSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        project = serializer.save(team_id=team_id, created_by=request.user)
        return Response(ProjectSerializer(project).data, status=status.HTTP_201_CREATED)


class ProjectDetail(APIView):
    """P2  GET /api/projects/<project_id>/
    P6  DELETE /api/projects/<project_id>/  -- the project and everything in it; team owner / admin or its creator only"""

    permission_classes = [IsAuthenticated]

    def get(self, request, project_id):
        project = get_project_for(request.user, project_id)
        return Response(ProjectDetailSerializer(project).data)

    def delete(self, request, project_id):
        project = get_project_for(request.user, project_id)
        if project.created_by_id != request.user.pk and not is_team_admin(request.user, project.team_id):
            raise PermissionDenied('팀 관리자나 프로젝트를 만든 사람만 삭제할 수 있어요.')
        delete_project(project)
        return Response(status=status.HTTP_204_NO_CONTENT)


class VersionCreate(APIView):
    """P3  POST /api/projects/<project_id>/versions/  -- starts the next version (version_no = max + 1)"""

    permission_classes = [IsAuthenticated]

    def post(self, request, project_id):
        project = get_project_for(request.user, project_id)
        version = create_version(project, request.user)
        return Response(VersionSerializer(version).data, status=status.HTTP_201_CREATED)


class PageCreate(APIView):
    """P4  POST /api/projects/<project_id>/pages/  -- registers a page URL (same URL twice -> 409)"""

    permission_classes = [IsAuthenticated]

    def post(self, request, project_id):
        project = get_project_for(request.user, project_id)
        serializer = PageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        page = register_page(project, **serializer.validated_data)
        return Response(PageSerializer(page).data, status=status.HTTP_201_CREATED)
