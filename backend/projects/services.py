from django.db import IntegrityError, transaction
from django.db.models import Max, Q

from scans import storage
from scans.models import Scan

from .common import Conflict
from .models import Project, ProjectPage, ProjectVersion

VERSION_ATTEMPTS = 3


def create_version(project: Project, user) -> ProjectVersion:
    """Next version_no = current max + 1. Two requests at once can pick the same number; the
    UNIQUE(project, version_no) constraint rejects the loser, which then simply tries again."""
    for attempt in range(VERSION_ATTEMPTS):
        try:
            with transaction.atomic():
                Project.objects.select_for_update().get(pk=project.pk)  # serializes writers on MySQL
                last = ProjectVersion.objects.filter(project=project).aggregate(m=Max('version_no'))['m'] or 0
                return ProjectVersion.objects.create(project=project, version_no=last + 1, created_by=user)
        except IntegrityError:
            if attempt == VERSION_ATTEMPTS - 1:
                raise Conflict('버전을 만들지 못했어요. 잠시 후 다시 시도해 주세요.') from None


def register_page(project: Project, url: str, title: str | None = None) -> ProjectPage:
    """`url` must already be normalized (see urlnorm). The same URL twice in a project is refused."""
    try:
        with transaction.atomic():
            return ProjectPage.objects.create(project=project, url=url, title=title)
    except IntegrityError:
        raise Conflict('이미 등록된 페이지 주소예요.') from None


def delete_project(project: Project) -> None:
    """Delete the project and everything under it (versions, pages, scans, tasks, comments: the schema's
    ON DELETE CASCADE), then the files of its scans. A file another scan still points at is kept (a re-scan
    of a saved copy shares the copy), and files go only after the rows are really gone."""
    with transaction.atomic():
        rows = Scan.objects.filter(version__project=project).values_list('screenshot_url', 'snapshot_url')
        files = {path for row in rows for path in row if path}
        project.delete()
        in_use = Scan.objects.filter(Q(screenshot_url__in=files) | Q(snapshot_url__in=files)).values_list('screenshot_url', 'snapshot_url')
        orphaned = files - {path for row in in_use for path in row}
        transaction.on_commit(lambda: [storage.delete(path) for path in orphaned])
