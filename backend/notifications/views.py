from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Notification


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ['id', 'type', 'actor', 'comment', 'scan', 'task', 'request', 'is_read', 'created_at']


class NotificationList(APIView):
    """N1 GET /api/notifications/?unread=true"""

    def get(self, request):
        qs = Notification.objects.filter(user=request.user)
        if request.query_params.get('unread') == 'true':
            qs = qs.filter(is_read=False)
        return Response(NotificationSerializer(qs[:100], many=True).data)


class NotificationRead(APIView):
    """N2 POST /api/notifications/read/  body: {"ids": [..]} or {} for all"""

    def post(self, request):
        qs = Notification.objects.filter(user=request.user, is_read=False)
        ids = request.data.get('ids')
        if ids:
            qs = qs.filter(id__in=ids)
        return Response({'updated': qs.update(is_read=True)})
