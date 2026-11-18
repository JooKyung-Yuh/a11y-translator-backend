from django.conf import settings
from django.db import models


class Comment(models.Model):
    scan = models.ForeignKey('scans.Scan', on_delete=models.CASCADE, related_name='comments')
    issue = models.ForeignKey('scans.Issue', on_delete=models.CASCADE, null=True, blank=True, related_name='comments')
    task = models.ForeignKey('tasks.Task', on_delete=models.CASCADE, null=True, blank=True, related_name='comments')
    parent_comment = models.ForeignKey('self', on_delete=models.CASCADE, null=True, blank=True, related_name='replies')
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='comments')
    body = models.TextField()
    pin_x = models.IntegerField(null=True, blank=True)
    pin_y = models.IntegerField(null=True, blank=True)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, db_column='resolved_by', related_name='+')
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'comments'
        ordering = ['id']


class CommentMention(models.Model):
    comment = models.ForeignKey(Comment, on_delete=models.CASCADE, related_name='mentions')
    mentioned_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')

    class Meta:
        db_table = 'comment_mentions'
        constraints = [models.UniqueConstraint(fields=['comment', 'mentioned_user'], name='uq_comment_mention')]
