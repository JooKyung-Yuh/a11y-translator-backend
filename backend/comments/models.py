from django.conf import settings
from django.db import models

# Tables follow docs/db/schema.sql (db_table, PK and column names).


class Comment(models.Model):
    """A comment on a scan screen. Optional anchors: a free pin (pin_x, pin_y), an issue, a task.
    A reply points at its thread's first comment (parent_comment_id); replies have no pin of their own."""

    comment_id = models.BigAutoField(primary_key=True)
    scan = models.ForeignKey('scans.Scan', on_delete=models.CASCADE, related_name='comments')
    issue = models.ForeignKey('scans.Issue', on_delete=models.CASCADE, null=True, blank=True, related_name='comments')
    task = models.ForeignKey('tasks.Task', on_delete=models.CASCADE, null=True, blank=True, related_name='comments')
    parent = models.ForeignKey('self', on_delete=models.CASCADE, null=True, blank=True, db_column='parent_comment_id',
                               related_name='replies')
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    body = models.TextField()
    pin_x = models.IntegerField(null=True, blank=True)  # px on the scan's viewport_width
    pin_y = models.IntegerField(null=True, blank=True)  # px on the scan's page_height
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    db_column='resolved_by', related_name='+')
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'comments'

    def __str__(self):
        return f'#{self.pk} {self.body[:30]}'


class CommentMention(models.Model):
    pk = models.CompositePrimaryKey('comment_id', 'mentioned_user_id')  # schema: PRIMARY KEY (comment_id, mentioned_user_id)
    comment = models.ForeignKey(Comment, on_delete=models.CASCADE, related_name='mentions')
    mentioned_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')

    class Meta:
        db_table = 'comment_mentions'
