from django.contrib import admin

from .models import Project, ProjectPage, ProjectVersion

admin.site.register([Project, ProjectVersion, ProjectPage])
