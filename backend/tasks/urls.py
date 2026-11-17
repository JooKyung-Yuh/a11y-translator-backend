from django.urls import path

from . import views

# K1 GET   /api/projects/<project_id>/tasks/
# K2 POST  /api/scans/<scan_id>/tasks/
# K3 PATCH /api/tasks/<task_id>/   (GET for one task as well)
urlpatterns = [
    path('projects/<int:project_id>/tasks/', views.ProjectTasks.as_view(), name='project-tasks'),
    path('scans/<int:scan_id>/tasks/', views.ScanTasks.as_view(), name='scan-tasks'),
    path('tasks/<int:task_id>/', views.TaskDetail.as_view(), name='task-detail'),
]
