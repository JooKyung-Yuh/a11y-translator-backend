from django.urls import path

from . import views

urlpatterns = [
    path('scans/<int:scan_id>/comments/', views.ScanComments.as_view()),
    path('comments/<int:comment_id>/', views.CommentDetail.as_view()),
    path('comments/<int:comment_id>/resolve/', views.CommentResolve.as_view()),
]
