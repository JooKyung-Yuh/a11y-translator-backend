from django.urls import path

from . import views

# K1 GET   /api/projects/<project_id>/tasks/
# K2 POST  /api/scans/<scan_id>/tasks/
# K3 PATCH /api/tasks/<task_id>/   (GET for one task as well)
# K4 POST  /api/tasks/<task_id>/assign/
# K5 POST  /api/tasks/<task_id>/transfer-requests/
# K6 POST  /api/transfer-requests/<request_id>/accept/  |  /reject/
urlpatterns = [
    path('projects/<int:project_id>/tasks/', views.ProjectTasks.as_view(), name='project-tasks'),
    path('scans/<int:scan_id>/tasks/', views.ScanTasks.as_view(), name='scan-tasks'),
    path('tasks/<int:task_id>/', views.TaskDetail.as_view(), name='task-detail'),
    path('tasks/<int:task_id>/assign/', views.TaskAssign.as_view(), name='task-assign'),
    path('tasks/<int:task_id>/transfer-requests/', views.TaskTransferRequests.as_view(), name='task-transfer-requests'),
    path('transfer-requests/<int:request_id>/accept/', views.TransferRequestRespond.as_view(accept=True), name='transfer-accept'),
    path('transfer-requests/<int:request_id>/reject/', views.TransferRequestRespond.as_view(accept=False), name='transfer-reject'),
]
