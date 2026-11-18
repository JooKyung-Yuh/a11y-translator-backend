"""T1–T6."""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from projects.models import Project

from .models import PERMISSION_ROLES, WORK_ROLES, ProjectMember, Team, TeamInvitation, TeamMember
from .permissions import is_team_admin


def member_row(m):
    return {'user_id': m.user_id, 'name': m.user.name, 'email': m.user.email,
            'permission_role': m.permission_role, 'work_role': m.work_role, 'joined_at': m.joined_at}


def ensure_member(user, team):
    if not TeamMember.objects.filter(team=team, user=user).exists():
        raise PermissionDenied('이 팀의 멤버가 아니에요.')


def ensure_admin(user, team):
    if not is_team_admin(user, team.pk):
        raise PermissionDenied('팀 owner 또는 admin만 할 수 있어요.')


class TeamCreate(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    work_role = serializers.ChoiceField(choices=WORK_ROLES, required=False, allow_null=True)


class Teams(APIView):
    """T1 POST /api/teams/  ·  T2 GET /api/teams/"""

    def get(self, request):
        rows = TeamMember.objects.filter(user=request.user).select_related('team').order_by('team_id')
        return Response([{'team_id': m.team_id, 'name': m.team.name, 'permission_role': m.permission_role,
                          'work_role': m.work_role} for m in rows])

    @transaction.atomic
    def post(self, request):
        s = TeamCreate(data=request.data)
        s.is_valid(raise_exception=True)
        team = Team.objects.create(name=s.validated_data['name'], created_by=request.user)
        TeamMember.objects.create(team=team, user=request.user, permission_role='owner',
                                  work_role=s.validated_data.get('work_role'))
        return Response({'team_id': team.pk, 'name': team.name}, status=status.HTTP_201_CREATED)


class Members(APIView):
    """T3 GET /api/teams/{team_id}/members/"""

    def get(self, request, team_id):
        team = get_object_or_404(Team, pk=team_id)
        ensure_member(request.user, team)
        rows = team.members.select_related('user').order_by('joined_at', 'user_id')
        return Response([member_row(m) for m in rows])


class MemberUpdate(serializers.Serializer):
    permission_role = serializers.ChoiceField(choices=PERMISSION_ROLES, required=False)
    work_role = serializers.ChoiceField(choices=WORK_ROLES, required=False, allow_null=True)


class MemberDetail(APIView):
    """T4 PATCH /api/teams/{team_id}/members/{user_id}/  (owner/admin; only an owner grants owner)"""

    def patch(self, request, team_id, user_id):
        team = get_object_or_404(Team, pk=team_id)
        ensure_admin(request.user, team)
        member = get_object_or_404(TeamMember, team=team, user_id=user_id)
        s = MemberUpdate(data=request.data)
        s.is_valid(raise_exception=True)
        new_role = s.validated_data.get('permission_role')
        if new_role == 'owner' and not team.members.filter(user=request.user, permission_role='owner').exists():
            raise PermissionDenied('owner 권한은 owner만 줄 수 있어요.')
        if member.permission_role == 'owner' and new_role and new_role != 'owner' \
                and team.members.filter(permission_role='owner').count() == 1:
            return Response({'detail': '마지막 owner는 내릴 수 없어요.'}, status=status.HTTP_400_BAD_REQUEST)
        for k, v in s.validated_data.items():
            setattr(member, k, v)
        member.save()
        return Response(member_row(member))


class InviteCreate(serializers.Serializer):
    email = serializers.EmailField()
    project_id = serializers.IntegerField(required=False, allow_null=True)
    permission_role = serializers.ChoiceField(choices=['admin', 'member'], default='member')
    work_role = serializers.ChoiceField(choices=WORK_ROLES, required=False, allow_null=True)


class Invitations(APIView):
    """T5 POST /api/teams/{team_id}/invitations/  — team invite, or project guest invite with project_id."""

    def post(self, request, team_id):
        team = get_object_or_404(Team, pk=team_id)
        ensure_admin(request.user, team)
        s = InviteCreate(data=request.data)
        s.is_valid(raise_exception=True)
        project = None
        if s.validated_data.get('project_id'):
            project = get_object_or_404(Project, pk=s.validated_data['project_id'], team=team)
        inv = TeamInvitation.objects.create(
            team=team, project=project, email=s.validated_data['email'].lower(),
            permission_role=s.validated_data['permission_role'], work_role=s.validated_data.get('work_role'),
            invited_by=request.user,
        )
        send_mail(f'[A11y] {team.name} 초대', f'초대 토큰: {inv.token}\nPOST /api/invitations/{inv.token}/accept/',
                  settings.DEFAULT_FROM_EMAIL, [inv.email])
        return Response({'invitation_id': inv.pk, 'token': inv.token, 'expires_at': inv.expires_at},
                        status=status.HTTP_201_CREATED)


class Accept(APIView):
    """T6 POST /api/invitations/{token}/accept/  — must be logged in with the invited email."""

    @transaction.atomic
    def post(self, request, token):
        inv = get_object_or_404(TeamInvitation.objects.select_for_update(), token=token)
        if inv.status != 'pending':
            return Response({'detail': '이미 사용했거나 취소된 초대예요.'}, status=status.HTTP_410_GONE)
        if inv.expires_at <= timezone.now():
            inv.status = 'expired'
            inv.save(update_fields=['status'])
            return Response({'detail': '만료된 초대예요.'}, status=status.HTTP_410_GONE)
        if inv.email != request.user.email.lower():
            raise PermissionDenied('초대받은 이메일로 로그인해야 해요.')
        try:
            if inv.project_id:
                ProjectMember.objects.get_or_create(project_id=inv.project_id, user=request.user)
            else:
                TeamMember.objects.get_or_create(team=inv.team, user=request.user,
                                                 defaults={'permission_role': inv.permission_role, 'work_role': inv.work_role})
        except IntegrityError:
            pass
        inv.status, inv.accepted_by = 'accepted', request.user
        inv.save(update_fields=['status', 'accepted_by'])
        return Response({'team_id': inv.team_id, 'project_id': inv.project_id})
