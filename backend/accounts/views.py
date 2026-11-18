"""A1–A3. Local email/password + token login stands in for Google sign-in (A1) until OAuth is set up."""
from django.contrib.auth import authenticate, get_user_model
from rest_framework import serializers, status
from rest_framework.authtoken.models import Token
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from teams.models import TeamMember

from .models import UserSettings


class RegisterSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(min_length=8, write_only=True)
    name = serializers.CharField(max_length=50)

    def validate_email(self, value):
        if get_user_model().objects.filter(email=value.lower()).exists():
            raise serializers.ValidationError('이미 가입된 이메일이에요.')
        return value.lower()


class SettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserSettings
        exclude = ['user']
        extra_kwargs = {
            'wcag_standard': {'help_text': ' | '.join(UserSettings.WCAG)},
        }

    def validate_wcag_standard(self, value):
        if value not in UserSettings.WCAG:
            raise serializers.ValidationError(f'one of {UserSettings.WCAG}')
        return value

    def validate_explain_role(self, value):
        if value not in ('designer', 'developer'):
            raise serializers.ValidationError('designer | developer')
        return value


def me_payload(user):
    teams = TeamMember.objects.filter(user=user).select_related('team')
    return {
        'user_id': user.pk, 'email': user.email, 'name': user.name, 'job_title': user.job_title,
        'teams': [{'team_id': m.team_id, 'name': m.team.name, 'permission_role': m.permission_role,
                   'work_role': m.work_role} for m in teams],
    }


class Register(APIView):
    """POST /api/auth/register/  {email, password, name} → {token, user}"""
    permission_classes = [AllowAny]

    def post(self, request):
        s = RegisterSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        user = get_user_model().objects.create_user(**s.validated_data)
        token, _ = Token.objects.get_or_create(user=user)
        return Response({'token': token.key, 'user': me_payload(user)}, status=status.HTTP_201_CREATED)


class Login(APIView):
    """POST /api/auth/login/  {email, password} → {token, user}   (A1 stand-in)"""
    permission_classes = [AllowAny]

    def post(self, request):
        user = authenticate(request, email=(request.data.get('email') or '').lower(), password=request.data.get('password'))
        if user is None:
            return Response({'detail': '이메일 또는 비밀번호가 틀렸어요.'}, status=status.HTTP_400_BAD_REQUEST)
        token, _ = Token.objects.get_or_create(user=user)
        return Response({'token': token.key, 'user': me_payload(user)})


class Me(APIView):
    """A2 GET /api/me/"""

    def get(self, request):
        return Response(me_payload(request.user))


class MySettings(APIView):
    """A3 GET / PATCH /api/me/settings/"""

    def get(self, request):
        obj, _ = UserSettings.objects.get_or_create(user=request.user)
        return Response(SettingsSerializer(obj).data)

    def patch(self, request):
        obj, _ = UserSettings.objects.get_or_create(user=request.user)
        s = SettingsSerializer(obj, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(s.data)
