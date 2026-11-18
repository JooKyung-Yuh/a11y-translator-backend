from django.contrib.auth import authenticate
from rest_framework import serializers, status
from rest_framework.authtoken.models import Token
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from teams.models import TeamMember
from .models import User, UserSettings


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ['id', 'email', 'name', 'job_title', 'profile_image_url']


class SettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserSettings
        exclude = ['user']


def token_response(user, code=status.HTTP_200_OK):
    token, _ = Token.objects.get_or_create(user=user)
    return Response({'token': token.key, 'user': UserSerializer(user).data}, status=code)


class Register(APIView):
    """Local stand-in for A1 Google sign-in: POST {email, password, name}"""
    permission_classes = [AllowAny]

    def post(self, request):
        email = (request.data.get('email') or '').strip().lower()
        password = request.data.get('password') or ''
        name = request.data.get('name') or email.split('@')[0]
        if not email or len(password) < 8:
            return Response({'detail': 'email and an 8+ char password are required'}, status=400)
        if User.objects.filter(email=email).exists():
            return Response({'detail': 'email already registered'}, status=400)
        user = User.objects.create_user(email=email, password=password, name=name)
        UserSettings.objects.create(user=user)
        return token_response(user, status.HTTP_201_CREATED)


class Login(APIView):
    """POST {email, password} -> {token}"""
    permission_classes = [AllowAny]

    def post(self, request):
        user = authenticate(request, email=(request.data.get('email') or '').lower(), password=request.data.get('password'))
        if user is None:
            return Response({'detail': 'invalid credentials'}, status=400)
        return token_response(user)


class Me(APIView):
    """A2 GET /api/me/ : user + teams with roles"""

    def get(self, request):
        teams = [
            {'id': m.team_id, 'name': m.team.name, 'permission_role': m.permission_role, 'work_role': m.work_role}
            for m in TeamMember.objects.filter(user=request.user).select_related('team')
        ]
        return Response({**UserSerializer(request.user).data, 'teams': teams})


class MySettings(APIView):
    """A3 GET/PATCH /api/me/settings/"""

    def get(self, request):
        s, _ = UserSettings.objects.get_or_create(user=request.user)
        return Response(SettingsSerializer(s).data)

    def patch(self, request):
        s, _ = UserSettings.objects.get_or_create(user=request.user)
        ser = SettingsSerializer(s, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save()
        return Response(ser.data)
