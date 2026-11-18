from django.urls import path

from . import views

# T1 POST /api/teams/  T2 GET /api/teams/  T3 GET /api/teams/<id>/members/
# T4 PATCH /api/teams/<id>/members/<user_id>/  T5 POST /api/teams/<id>/invitations/
# T6 POST /api/invitations/<token>/accept/
urlpatterns = [
    path('teams/', views.Teams.as_view(), name='teams'),
    path('teams/<int:team_id>/members/', views.Members.as_view(), name='team-members'),
    path('teams/<int:team_id>/members/<int:user_id>/', views.MemberDetail.as_view(), name='team-member-detail'),
    path('teams/<int:team_id>/invitations/', views.Invitations.as_view(), name='team-invitations'),
    path('invitations/<str:token>/accept/', views.Accept.as_view(), name='invitation-accept'),
]
