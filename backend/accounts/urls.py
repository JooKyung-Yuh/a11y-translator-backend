from django.urls import path

from . import views

urlpatterns = [
    path('auth/register/', views.Register.as_view()),
    path('auth/login/', views.Login.as_view()),
    path('me/', views.Me.as_view()),
    path('me/settings/', views.MySettings.as_view()),
]
