from django.db import transaction
from django.db.models import Q
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from scans.permissions import get_scan_for

from .models import Comment
from .serializers import CommentCreateSerializer, CommentSerializer
from .services import save_mentions


def with_details(comments):
    return comments.select_related('author', 'parent').prefetch_related('mentions')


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
            save_mentions(comment)
        comment = with_details(Comment.objects).get(pk=comment.pk)
        return Response(CommentSerializer(comment).data, status=status.HTTP_201_CREATED)
