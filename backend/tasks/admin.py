from django.contrib import admin

from .models import RoleRule, Task, TaskAssignment, TaskTransferRequest

admin.site.register([RoleRule, Task, TaskAssignment, TaskTransferRequest])
