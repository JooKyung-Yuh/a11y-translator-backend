from django.urls import path

from . import views

# K2 POST /api/scans/<scan_id>/tasks/
urlpatterns = [
    path('scans/<int:scan_id>/tasks/', views.ScanTasks.as_view(), name='scan-tasks'),
]
