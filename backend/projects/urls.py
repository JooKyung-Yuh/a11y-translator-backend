from django.urls import path

# P1 GET/POST /api/teams/<team_id>/projects/
# P2 GET      /api/projects/<project_id>/
# P3 POST     /api/projects/<project_id>/versions/
# P4 POST     /api/projects/<project_id>/pages/
# (P5 POST /api/scans/<scan_id>/file/ lives in scans.urls because it acts on a scan)
urlpatterns = []
