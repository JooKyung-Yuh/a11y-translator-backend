from django.conf import settings
from django.db import models

PERMISSION_ROLES = [('owner', 'owner'), ('admin', 'admin'), ('member', 'member')]
WORK_ROLES = [('designer', 'designer'), ('developer', 'developer'), ('pm', 'pm'), ('qa', 'qa')]


class Team(models.Model):
    name = models.CharField(max_length=100)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, db_column='created_by', related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'teams'


class TeamMember(models.Model):
    """user <-> team junction (M:N). Composite PK like the schema."""
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name='members')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='team_memberships')
    permission_role = models.CharField(max_length=20, choices=PERMISSION_ROLES, default='member')
    work_role = models.CharField(max_length=20, choices=WORK_ROLES, null=True, blank=True)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'team_members'
        indexes = [models.Index(fields=['team', 'work_role'], name='ix_team_members_role')]
        constraints = [
            models.UniqueConstraint(fields=['team', 'user'], name='uq_team_member'),
            models.CheckConstraint(condition=models.Q(permission_role__in=['owner', 'admin', 'member']), name='ck_tm_permission'),
            models.CheckConstraint(condition=models.Q(work_role__isnull=True) | models.Q(work_role__in=['designer', 'developer', 'pm', 'qa']), name='ck_tm_work_role'),
        ]


class TeamInvitation(models.Model):
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name='invitations')
    project = models.ForeignKey('projects.Project', on_delete=models.CASCADE, null=True, blank=True, related_name='invitations')
    email = models.CharField(max_length=255)
    permission_role = models.CharField(max_length=20, default='member')
    work_role = models.CharField(max_length=20, null=True, blank=True)
    token = models.CharField(max_length=64, unique=True)
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, db_column='invited_by', related_name='+')
    status = models.CharField(max_length=10, default='pending')
    accepted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, db_column='accepted_by', related_name='+')
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'team_invitations'
        constraints = [models.CheckConstraint(condition=models.Q(status__in=['pending', 'accepted', 'revoked', 'expired']), name='ck_inv_status')]
