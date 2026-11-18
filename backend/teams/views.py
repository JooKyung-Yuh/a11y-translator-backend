import secrets
from datetime import timedelta

from django.core.mail import send_mail
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from projects.models import ProjectMember
from .models import Team, TeamInvitation, TeamMember, WORK_ROLES
from .permissions import require_team_member

INVITE_DAYS = 7


class TeamSerializer(serializers.ModelSerializer):
    class Meta:
        model = Team
        fields = ['id', 'name', 'created_by', 'created_at']
        read_only_fields = ['created_by', 'created_at']


class MemberSerializer(serializers.ModelSerializer):
    email = serializers.CharField(source='user.email', read_only=True)
    name = serializers.CharField(source='user.name', read_only=True)

    class Meta:
        model = TeamMember
        fields = ['user', 'email', 'name', 'permission_role', 'work_role', 'joined_at']
        read_only_fields = ['user', 'joined_at']


class TeamList(APIView):
    """T1 POST /api/teams/ (creator becomes owner) · T2 GET /api/teams/"""

    def get(self, request):
        teams = Team.objects.filter(members__user=request.user).order_by('id')
        return Response(TeamSerializer(teams, many=True).data)

    @transaction.atomic
    def post(self, request):
        ser = TeamSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        team = ser.save(created_by=request.user)
        TeamMember.objects.create(team=team, user=request.user, permission_role='owner',
                                  work_role=request.data.get('work_role'))
        return Response(TeamSerializer(team).data, status=201)


class TeamMembers(APIView):
    """T3 GET /api/teams/{team_id}/members/"""

    def get(self, request, team_id):
        team = get_object_or_404(Team, pk=team_id)
        require_team_member(request.user, team)
        qs = team.members.select_related('user').order_by('joined_at')
        return Response(MemberSerializer(qs, many=True).data)


class TeamMemberDetail(APIView):
    """T4 PATCH /api/teams/{team_id}/members/{user_id}/ (owner/admin only)"""

    def patch(self, request, team_id, user_id):
        team = get_object_or_404(Team, pk=team_id)
        require_team_member(request.user, team, roles=['owner', 'admin'])
        member = get_object_or_404(TeamMember, team=team, user_id=user_id)
        ser = MemberSerializer(member, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save()
        return Response(ser.data)


class InvitationCreate(APIView):
    """T5 POST /api/teams/{team_id}/invitations/ {email, work_role?, permission_role?, project_id?}"""

    def post(self, request, team_id):
        team = get_object_or_404(Team, pk=team_id)
        require_team_member(request.user, team, roles=['owner', 'admin'])
        email = (request.data.get('email') or '').strip().lower()
        if not email:
            return Response({'detail': 'email is required'}, status=400)
        project = None
        if request.data.get('project_id'):
            project = get_object_or_404(team.projects, pk=request.data['project_id'])
        work_role = request.data.get('work_role')
        if work_role and work_role not in dict(WORK_ROLES):
            return Response({'detail': 'invalid work_role'}, status=400)
        inv = TeamInvitation.objects.create(
            team=team, project=project, email=email,
            permission_role=request.data.get('permission_role', 'member'),
            work_role=work_role, token=secrets.token_hex(32), invited_by=request.user,
            expires_at=timezone.now() + timedelta(days=INVITE_DAYS),
        )
        # local: printed to the console (EMAIL_BACKEND)
        send_mail(f'Invitation to {team.name}', f'Accept: /api/invitations/{inv.token}/accept/', None, [email])
        return Response({'id': inv.id, 'token': inv.token, 'expires_at': inv.expires_at}, status=201)


class InvitationAccept(APIView):
    """T6 POST /api/invitations/{token}/accept/"""

    @transaction.atomic
    def post(self, request, token):
        inv = get_object_or_404(TeamInvitation.objects.select_for_update(), token=token)
        if inv.status != 'pending':
            return Response({'detail': f'invitation is {inv.status}'}, status=400)
        if inv.expires_at < timezone.now():
            inv.status = 'expired'
            inv.save(update_fields=['status'])
            return Response({'detail': 'invitation expired'}, status=400)
        if inv.email != request.user.email:
            return Response({'detail': 'invitation was sent to another email'}, status=403)
        if inv.project_id:
            ProjectMember.objects.get_or_create(project_id=inv.project_id, user=request.user)
        else:
            TeamMember.objects.get_or_create(team=inv.team, user=request.user, defaults={
                'permission_role': inv.permission_role, 'work_role': inv.work_role})
        inv.status, inv.accepted_by = 'accepted', request.user
        inv.save(update_fields=['status', 'accepted_by'])
        return Response({'team_id': inv.team_id, 'project_id': inv.project_id})
