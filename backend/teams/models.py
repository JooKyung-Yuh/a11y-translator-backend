"""A-03 / A-11: teams, team_members, team_invitations, project_members (docs/db/schema.sql)."""
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

PERMISSION_ROLES = ['owner', 'admin', 'member']
WORK_ROLES = ['designer', 'developer', 'pm', 'qa']


class Team(models.Model):
    id = models.BigAutoField(primary_key=True, db_column='team_id')
    name = models.CharField(max_length=100)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, db_column='created_by', related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'teams'

    def __str__(self):
        return self.name


class TeamMember(models.Model):
    """user ↔ team junction. Django needs one surrogate pk; (team, user) is kept unique like the schema's composite PK."""
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name='members')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='team_memberships')
    permission_role = models.CharField(max_length=20, default='member')
    work_role = models.CharField(max_length=20, null=True, blank=True)
    joined_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'team_members'
        constraints = [
            models.UniqueConstraint(fields=['team', 'user'], name='PK_TEAM_MEMBERS'),
            models.CheckConstraint(condition=models.Q(permission_role__in=PERMISSION_ROLES), name='CK_tm_permission'),
            models.CheckConstraint(condition=models.Q(work_role__isnull=True) | models.Q(work_role__in=WORK_ROLES), name='CK_tm_work_role'),
        ]
        indexes = [models.Index(fields=['team', 'work_role'], name='IX_team_members_role')]


class ProjectMember(models.Model):
    """Outside guests of one project (not team members)."""
    project = models.ForeignKey('projects.Project', on_delete=models.CASCADE, related_name='guests')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='project_guest_of')
    role = models.CharField(max_length=20, default='viewer')
    joined_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'project_members'
        constraints = [
            models.UniqueConstraint(fields=['project', 'user'], name='PK_PROJECT_MEMBERS'),
            models.CheckConstraint(condition=models.Q(role__in=['editor', 'viewer']), name='CK_pm_role'),
        ]


def _token():
    return secrets.token_hex(32)


def _expires():
    return timezone.now() + timedelta(days=7)


class TeamInvitation(models.Model):
    STATUSES = ['pending', 'accepted', 'revoked', 'expired']
    id = models.BigAutoField(primary_key=True, db_column='invitation_id')
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name='invitations')
    project = models.ForeignKey('projects.Project', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    email = models.EmailField(max_length=255)
    permission_role = models.CharField(max_length=20, default='member')
    work_role = models.CharField(max_length=20, null=True, blank=True)
    token = models.CharField(max_length=64, unique=True, default=_token)
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, db_column='invited_by', related_name='+')
    status = models.CharField(max_length=10, default='pending')
    accepted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, db_column='accepted_by', related_name='+')
    expires_at = models.DateTimeField(default=_expires)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'team_invitations'
        constraints = [models.CheckConstraint(condition=models.Q(status__in=['pending', 'accepted', 'revoked', 'expired']), name='CK_inv_status')]
