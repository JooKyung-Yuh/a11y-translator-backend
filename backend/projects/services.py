from django.db import IntegrityError, transaction
from django.db.models import Max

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
