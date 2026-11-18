from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from notifications.services import notify
from scans.views import get_scan_or_403
from .models import Comment, CommentMention
from .services import find_mentions


class CommentSerializer(serializers.ModelSerializer):
    mentions = serializers.SerializerMethodField()

    class Meta:
        model = Comment
        fields = ['id', 'scan', 'issue', 'task', 'parent_comment', 'author', 'body', 'pin_x', 'pin_y',
                  'resolved_by', 'resolved_at', 'created_at', 'mentions']
        read_only_fields = ['scan', 'author', 'resolved_by', 'resolved_at', 'created_at']

    def get_mentions(self, c):
        return list(c.mentions.values_list('mentioned_user_id', flat=True))


def save_mentions(comment, actor):
    """Replace this comment's mentions and notify newly mentioned people."""
    team_id = comment.scan.project.team_id if comment.scan.project else None
    users = find_mentions(comment.body, team_id) if team_id else []
    old = set(comment.mentions.values_list('mentioned_user_id', flat=True))
    comment.mentions.exclude(mentioned_user__in=users).delete()
    for u in users:
        CommentMention.objects.get_or_create(comment=comment, mentioned_user=u)
        if u.id not in old:
            notify(u, 'mention', actor=actor, comment=comment)


def get_comment_or_403(user, comment_id):
    comment = get_object_or_404(Comment.objects.select_related('scan'), pk=comment_id)
    get_scan_or_403(user, comment.scan_id)
    return comment


class ScanComments(APIView):
    """C1 GET /api/scans/{scan_id}/comments/?issue_id=&task_id=&resolved= · C2 POST"""

    def get(self, request, scan_id):
        scan = get_scan_or_403(request.user, scan_id)
        qs = scan.comments.all()
        for p in ['issue_id', 'task_id']:
            if request.query_params.get(p):
                qs = qs.filter(**{p: request.query_params[p]})
        if request.query_params.get('resolved') in ('true', 'false'):
            qs = qs.filter(resolved_at__isnull=request.query_params['resolved'] == 'false')
        return Response(CommentSerializer(qs.prefetch_related('mentions'), many=True).data)

    @transaction.atomic
    def post(self, request, scan_id):
        scan = get_scan_or_403(request.user, scan_id)
        ser = CommentSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        if data.get('issue') and data['issue'].scan_id != scan.id:
            return Response({'detail': 'issue belongs to another scan'}, status=400)
        if data.get('task') and (scan.project is None or data['task'].project_id != scan.project.id):
            return Response({'detail': 'task belongs to another project'}, status=400)
        if data.get('parent_comment') and data['parent_comment'].scan_id != scan.id:
            return Response({'detail': 'parent comment belongs to another scan'}, status=400)
        comment = ser.save(scan=scan, author=request.user)
        save_mentions(comment, request.user)
        return Response(CommentSerializer(comment).data, status=201)


class CommentDetail(APIView):
    """C3 PATCH {body} · C4 DELETE /api/comments/{comment_id}/ (author only)"""

    def patch(self, request, comment_id):
        comment = get_comment_or_403(request.user, comment_id)
        if comment.author_id != request.user.id:
            raise PermissionDenied('only the author can edit')
        comment.body = request.data.get('body', comment.body)
        comment.save(update_fields=['body'])
        save_mentions(comment, request.user)
        return Response(CommentSerializer(comment).data)

    def delete(self, request, comment_id):
        comment = get_comment_or_403(request.user, comment_id)
        if comment.author_id != request.user.id:
            raise PermissionDenied('only the author can delete')
        comment.delete()  # replies cascade
        return Response(status=204)


class CommentResolve(APIView):
    """C5 POST /api/comments/{comment_id}/resolve/ {resolved: true|false}"""

    def post(self, request, comment_id):
        comment = get_comment_or_403(request.user, comment_id)
        if request.data.get('resolved', True) in (False, 'false'):
            comment.resolved_by, comment.resolved_at = None, None
        else:
            comment.resolved_by, comment.resolved_at = request.user, timezone.now()
        comment.save(update_fields=['resolved_by', 'resolved_at'])
        return Response(CommentSerializer(comment).data)
