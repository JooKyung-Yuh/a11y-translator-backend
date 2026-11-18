from django.urls import path

from . import views

# P1 GET/POST /api/teams/<team_id>/projects/
# P2 GET      /api/projects/<project_id>/
# P6 DELETE   /api/projects/<project_id>/
# P3 POST     /api/projects/<project_id>/versions/
# P4 POST     /api/projects/<project_id>/pages/
# (P5 POST /api/scans/<scan_id>/file/ lives in scans.urls because it acts on a scan)
urlpatterns = [
    path('teams/<int:team_id>/projects/', views.TeamProjects.as_view(), name='team-projects'),
    path('projects/<int:project_id>/', views.ProjectDetail.as_view(), name='project-detail'),
    path('projects/<int:project_id>/versions/', views.VersionCreate.as_view(), name='project-versions'),
    path('projects/<int:project_id>/pages/', views.PageCreate.as_view(), name='project-pages'),
]
