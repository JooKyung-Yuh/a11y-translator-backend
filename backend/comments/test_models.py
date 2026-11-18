from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from tasks.testing import make_issue, make_project, make_scan, make_task, make_user

from .models import Comment, CommentMention


def make_comment(scan, author=None, **kw):
    kw.setdefault('body', 'hello')
    return Comment.objects.create(scan=scan, author=author or scan.scanned_by, **kw)


class CommentModelTests(TestCase):
    def setUp(self):
        self.scan = make_scan()

    def test_free_pin_comment(self):
        c = make_comment(self.scan, pin_x=10, pin_y=20)
        self.assertEqual((c.pin_x, c.pin_y, c.issue_id, c.task_id, c.parent_id), (10, 20, None, None, None))
        self.assertIsNone(c.resolved_at)

    def test_deleting_a_comment_deletes_its_replies_and_mentions(self):
        root = make_comment(self.scan)
        reply = make_comment(self.scan, parent=root)
        CommentMention.objects.create(comment=reply, mentioned_user=make_user())
        root.delete()
        self.assertEqual(Comment.objects.count() + CommentMention.objects.count(), 0)

    def test_deleting_the_scan_deletes_its_comments(self):
        make_comment(self.scan, issue=make_issue(self.scan))
        self.scan.delete()
        self.assertEqual(Comment.objects.count(), 0)

    def test_deleting_the_task_deletes_its_comments(self):
        task = make_task(make_project())
        make_comment(self.scan, task=task)
        task.delete()
        self.assertEqual(Comment.objects.count(), 0)

    def test_author_cannot_be_hard_deleted(self):
        author = make_user()
        make_comment(self.scan, author=author)
        with self.assertRaises(ProtectedError):
            author.delete()

    def test_one_mention_row_per_user_and_comment(self):
        c, user = make_comment(self.scan), make_user()
        CommentMention.objects.create(comment=c, mentioned_user=user)
        with self.assertRaises(IntegrityError), transaction.atomic():
            CommentMention.objects.create(comment=c, mentioned_user=user)

    def test_resolver_deleted_keeps_the_comment(self):
        resolver = make_user()
        c = make_comment(self.scan, resolved_by=resolver)
        resolver.delete()
        c.refresh_from_db()
        self.assertIsNone(c.resolved_by_id)
