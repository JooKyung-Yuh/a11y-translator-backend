from django.urls import path

from . import views

# S1 POST /api/scans/
# S2 GET  /api/scans/<scan_id>/
# S3 GET  /api/scans/<scan_id>/issues/
# S4 GET  /api/scans/<scan_id>/issues/<issue_id>/
# S5 GET  /api/scans/<scan_id>/screenshot/
# S6 GET  /api/scans/?unfiled=true
# P5 POST /api/scans/<scan_id>/file/
urlpatterns = [
    path('scans/', views.ScanList.as_view(), name='scan-list'),
    path('scans/<int:scan_id>/', views.ScanDetail.as_view(), name='scan-detail'),
    path('scans/<int:scan_id>/issues/', views.ScanIssueList.as_view(), name='scan-issues'),
    path('scans/<int:scan_id>/issues/<int:issue_id>/', views.ScanIssueDetail.as_view(), name='scan-issue-detail'),
    path('scans/<int:scan_id>/screenshot/', views.ScanScreenshot.as_view(), name='scan-screenshot'),
    path('scans/<int:scan_id>/file/', views.ScanFile.as_view(), name='scan-file'),
]
