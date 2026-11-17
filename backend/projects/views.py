from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .common import ensure_team_member, get_project_for
from .models import Project
from .serializers import ProjectDetailSerializer, ProjectSerializer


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
    """P2  GET /api/projects/<project_id>/"""

    permission_classes = [IsAuthenticated]

    def get(self, request, project_id):
        project = get_project_for(request.user, project_id)
        return Response(ProjectDetailSerializer(project).data)
