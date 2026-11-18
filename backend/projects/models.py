from django.conf import settings
from django.db import models


class Project(models.Model):
    team = models.ForeignKey('teams.Team', on_delete=models.CASCADE, related_name='projects')
    name = models.CharField(max_length=100)
    base_url = models.CharField(max_length=700)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, db_column='created_by', related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'projects'


class ProjectMember(models.Model):
    """Outside guest of one project (not a team member)."""
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='guests')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='guest_projects')
    role = models.CharField(max_length=20, default='viewer')
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'project_members'
        constraints = [
            models.UniqueConstraint(fields=['project', 'user'], name='uq_project_member'),
            models.CheckConstraint(condition=models.Q(role__in=['editor', 'viewer']), name='ck_pm_role'),
        ]


class ProjectVersion(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='versions')
    version_no = models.IntegerField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, db_column='created_by', related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'project_versions'
        constraints = [models.UniqueConstraint(fields=['project', 'version_no'], name='uq_version_no')]


class ProjectPage(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='pages')
    url = models.CharField(max_length=700)
    title = models.CharField(max_length=255, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'project_pages'
        constraints = [models.UniqueConstraint(fields=['project', 'url'], name='uq_page_url')]
