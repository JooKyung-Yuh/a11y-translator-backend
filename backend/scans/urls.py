from django.urls import path

from . import views

urlpatterns = [
    path('scans/', views.ScanList.as_view()),
    path('scans/<int:scan_id>/', views.ScanDetail.as_view()),
    path('scans/<int:scan_id>/issues/', views.ScanIssues.as_view()),
    path('scans/<int:scan_id>/issues/<int:issue_id>/', views.IssueDetail.as_view()),
    path('scans/<int:scan_id>/screenshot/', views.ScanScreenshot.as_view()),
]
