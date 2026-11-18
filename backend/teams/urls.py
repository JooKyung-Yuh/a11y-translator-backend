from django.urls import path

from . import views

urlpatterns = [
    path('teams/', views.TeamList.as_view()),
    path('teams/<int:team_id>/members/', views.TeamMembers.as_view()),
    path('teams/<int:team_id>/members/<int:user_id>/', views.TeamMemberDetail.as_view()),
    path('teams/<int:team_id>/invitations/', views.InvitationCreate.as_view()),
    path('invitations/<str:token>/accept/', views.InvitationAccept.as_view()),
]
