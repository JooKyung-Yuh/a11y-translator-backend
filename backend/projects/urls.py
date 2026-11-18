from django.urls import path

from . import views

urlpatterns = [
    path('teams/<int:team_id>/projects/', views.TeamProjects.as_view()),
    path('projects/<int:project_id>/', views.ProjectDetail.as_view()),
    path('projects/<int:project_id>/versions/', views.ProjectVersions.as_view()),
    path('projects/<int:project_id>/pages/', views.ProjectPages.as_view()),
    path('scans/<int:scan_id>/file/', views.ScanFile.as_view()),
]
