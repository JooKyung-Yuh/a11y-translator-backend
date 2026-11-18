from django.urls import path

from . import views

# N1 GET /api/notifications/   N2 POST /api/notifications/read/
urlpatterns = [
    path('notifications/', views.Notifications.as_view(), name='notifications'),
    path('notifications/read/', views.MarkRead.as_view(), name='notifications-read'),
]
