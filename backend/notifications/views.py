"""N1–N2."""
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Notification


def row(n):
    return {'notification_id': n.pk, 'type': n.type, 'actor_id': n.actor_id, 'comment_id': n.comment_id,
            'scan_id': n.scan_id, 'task_id': n.task_id, 'request_id': n.request_id,
            'is_read': n.is_read, 'created_at': n.created_at}


class Notifications(APIView):
    """N1 GET /api/notifications/?unread=true"""

    def get(self, request):
        qs = Notification.objects.filter(user=request.user)
        if request.query_params.get('unread') in ('true', '1'):
            qs = qs.filter(is_read=False)
        return Response([row(n) for n in qs[:100]])


class MarkRead(APIView):
    """N2 POST /api/notifications/read/  {ids: [...]} — no ids marks all."""

    def post(self, request):
        qs = Notification.objects.filter(user=request.user, is_read=False)
        ids = request.data.get('ids')
        if ids:
            qs = qs.filter(pk__in=ids)
        return Response({'updated': qs.update(is_read=True)})
