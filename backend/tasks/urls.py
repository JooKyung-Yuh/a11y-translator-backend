from django.urls import path

from . import views

urlpatterns = [
    path('projects/<int:project_id>/tasks/', views.ProjectTasks.as_view()),
    path('scans/<int:scan_id>/tasks/', views.ScanTasks.as_view()),
    path('tasks/<int:task_id>/', views.TaskDetail.as_view()),
    path('tasks/<int:task_id>/assign/', views.TaskAssign.as_view()),
    path('tasks/<int:task_id>/transfer-requests/', views.TaskTransferCreate.as_view()),
    path('transfer-requests/<int:request_id>/<str:action>/', views.TaskTransferRespond.as_view()),
]
