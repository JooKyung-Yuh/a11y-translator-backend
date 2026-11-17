from django.urls import path

from . import views

# C1 GET    /api/scans/<scan_id>/comments/
# C2 POST   /api/scans/<scan_id>/comments/
# C3 PATCH  /api/comments/<comment_id>/
# C4 DELETE /api/comments/<comment_id>/
# C5 POST   /api/comments/<comment_id>/resolve/
urlpatterns = [
    path('scans/<int:scan_id>/comments/', views.ScanComments.as_view(), name='scan-comments'),
    path('comments/<int:comment_id>/', views.CommentDetail.as_view(), name='comment-detail'),
    path('comments/<int:comment_id>/resolve/', views.CommentResolve.as_view(), name='comment-resolve'),
]
