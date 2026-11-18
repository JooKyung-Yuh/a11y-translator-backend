from django.conf import settings
from django.db import models

# Tables follow docs/db/schema.sql (db_table, PK and column names). `project_members` belongs to A.


class Project(models.Model):
    project_id = models.BigAutoField(primary_key=True)
    team = models.ForeignKey('teams.Team', on_delete=models.CASCADE, related_name='projects')
    name = models.CharField(max_length=100)
    base_url = models.CharField(max_length=700)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, db_column='created_by', related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'projects'


class ProjectVersion(models.Model):
    version_id = models.BigAutoField(primary_key=True)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='versions')
    version_no = models.IntegerField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, db_column='created_by', related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'project_versions'
        constraints = [models.UniqueConstraint(fields=['project', 'version_no'], name='UQ_version_no')]


class ProjectPage(models.Model):
    page_id = models.BigAutoField(primary_key=True)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='pages')
    url = models.CharField(max_length=700)
    title = models.CharField(max_length=255, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'project_pages'
        constraints = [models.UniqueConstraint(fields=['project', 'url'], name='UQ_page_url')]
