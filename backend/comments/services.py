from tasks import team

from .mentions import find_mentions
from .models import Comment, CommentMention


def people_for(scan) -> dict:
    """{user_id: name} of who can be mentioned on this scan: everyone in its project, or only the owner of an unfiled scan."""
    if scan.version_id is None:
        return team.names_of([scan.scanned_by_id])
    return team.people_of_project(scan.version.project)


def save_mentions(comment: Comment) -> set:
    """Make comment_mentions match the @names in the body. Returns the ids that were not mentioned before."""
    wanted = find_mentions(comment.body, people_for(comment.scan))
    current = set(CommentMention.objects.filter(comment=comment).values_list('mentioned_user_id', flat=True))
    CommentMention.objects.filter(comment=comment, mentioned_user_id__in=current - wanted).delete()
    CommentMention.objects.bulk_create([CommentMention(comment=comment, mentioned_user_id=uid) for uid in sorted(wanted - current)])
    return wanted - current
