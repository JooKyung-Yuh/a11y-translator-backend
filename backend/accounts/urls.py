from django.urls import path

from . import views

# A1 (local stand-in) POST /api/auth/register/ · POST /api/auth/login/
# A2 GET /api/me/   A3 GET|PATCH /api/me/settings/
urlpatterns = [
    path('auth/register/', views.Register.as_view(), name='auth-register'),
    path('auth/login/', views.Login.as_view(), name='auth-login'),
    path('me/', views.Me.as_view(), name='me'),
    path('me/settings/', views.MySettings.as_view(), name='me-settings'),
]
