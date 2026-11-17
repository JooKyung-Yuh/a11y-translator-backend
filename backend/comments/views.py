from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from scans.permissions import can_access_scan, get_scan_for
from tasks.notify import notify_later

from .models import Comment
from .serializers import CommentCreateSerializer, CommentSerializer, CommentUpdateSerializer, ResolveSerializer
from .services import save_mentions


def with_details(comments):
    return comments.select_related('author', 'parent').prefetch_related('mentions')


def get_comment_for(user, comment_id) -> Comment:
    """404 when the comment does not exist, 403 when the user may not open its scan."""
    comment = get_object_or_404(Comment.objects.select_related('scan__version'), pk=comment_id)
    if not can_access_scan(user, comment.scan):
        raise PermissionDenied()
    return comment


def notify_mentioned(comment, user_ids) -> None:
    for user_id in sorted(user_ids):
        notify_later(user_id, 'mention', actor=comment.author, comment=comment)


def ensure_author(user, comment) -> None:
    if comment.author_id != user.pk:
        raise PermissionDenied('작성자만 고치거나 지울 수 있어요.')


class ScanComments(APIView):
    """C1  GET  /api/scans/<scan_id>/comments/?issue_id=&task_id=&resolved=true|false  -- oldest first, replies included
           (`resolved` filters whole threads).
    C2  POST /api/scans/<scan_id>/comments/  -- body + optional pin_x/pin_y, issue_id, task_id, parent_comment_id;
           @이름 in the body becomes comment_mentions. Same access as the scan."""

    permission_classes = [IsAuthenticated]

    def get(self, request, scan_id):
        scan = get_scan_for(request.user, scan_id)
        comments = with_details(scan.comments.all()).order_by('created_at', 'comment_id')
        params = request.query_params
        for name in ('issue_id', 'task_id'):
            if params.get(name):
                if not params[name].isdigit():
                    raise ValidationError({name: ['숫자 id 여야 해요.']})
                comments = comments.filter(**{name: int(params[name])})
        if params.get('resolved'):
            if params['resolved'] not in ('true', 'false'):
                raise ValidationError({'resolved': ['true 또는 false 여야 해요.']})
            open_ = params['resolved'] == 'false'
            comments = comments.filter(Q(parent__isnull=True, resolved_at__isnull=open_)
                                       | Q(parent__isnull=False, parent__resolved_at__isnull=open_))
        return Response(CommentSerializer(comments, many=True).data)

    def post(self, request, scan_id):
        scan = get_scan_for(request.user, scan_id)
        serializer = CommentCreateSerializer(data=request.data, context={'scan': scan})
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            comment = Comment.objects.create(scan=scan, author=request.user, **serializer.validated_data)
            notify_mentioned(comment, save_mentions(comment))
        comment = with_details(Comment.objects).get(pk=comment.pk)
        return Response(CommentSerializer(comment).data, status=status.HTTP_201_CREATED)


class CommentDetail(APIView):
    """C3  PATCH  /api/comments/<comment_id>/  -- the author edits the body / moves the pin; @mentions are re-read
    C4  DELETE /api/comments/<comment_id>/  -- the author deletes it; replies go with it"""

    permission_classes = [IsAuthenticated]

    def patch(self, request, comment_id):
        comment = get_comment_for(request.user, comment_id)
        ensure_author(request.user, comment)
        serializer = CommentUpdateSerializer(comment, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            for name, value in serializer.validated_data.items():
                setattr(comment, name, value)
            comment.save()
            notify_mentioned(comment, save_mentions(comment))  # only the people newly mentioned by the edit
        return Response(CommentSerializer(with_details(Comment.objects).get(pk=comment.pk)).data)

    def delete(self, request, comment_id):
        comment = get_comment_for(request.user, comment_id)
        ensure_author(request.user, comment)
        comment.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class CommentResolve(APIView):
    """C5  POST /api/comments/<comment_id>/resolve/  {"resolved": true (default) | false}
    Resolves or reopens a whole thread, so only its first comment takes it. Anyone who can open the scan."""

    permission_classes = [IsAuthenticated]

    def post(self, request, comment_id):
        comment = get_comment_for(request.user, comment_id)
        if comment.parent_id is not None:
            raise ValidationError('스레드의 첫 코멘트에서 해결·다시 열기를 해 주세요.')
        serializer = ResolveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if serializer.validated_data['resolved']:
            if comment.resolved_at is None:  # resolving twice keeps who resolved it first
                comment.resolved_by, comment.resolved_at = request.user, timezone.now()
        else:
            comment.resolved_by, comment.resolved_at = None, None
        comment.save(update_fields=['resolved_by', 'resolved_at'])
        return Response(CommentSerializer(with_details(Comment.objects).get(pk=comment.pk)).data)
