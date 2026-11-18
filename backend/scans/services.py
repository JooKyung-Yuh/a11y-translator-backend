import logging

from django.apps import apps
from django.core.exceptions import FieldError
from django.db import transaction
from django.utils import timezone

from . import storage
from .models import Issue, IssueElement, Scan
from .parse import parse_axe
from .runner import RunResult, ScanFailed, run_scan
from .signals import scan_completed

logger = logging.getLogger(__name__)

DEFAULT_STANDARD = 'wcag_2_1_aa'  # same default as user_settings.wcag_standard in docs/db/schema.sql
VIEWPORT_WIDTH = 1440
ERROR_MESSAGE_MAX = 500  # scans.error_message is VARCHAR(500)


def _announce(scan: Scan) -> None:
    # send_robust: a failing receiver (another app's code) must not break the scan or the other receivers
    for receiver, result in scan_completed.send_robust(sender=Scan, scan=scan):
        if isinstance(result, Exception):
            logger.error('scan_completed receiver %r failed for scan %s', receiver, scan.pk, exc_info=result)


def complete_scan(scan: Scan) -> bool:
    """queued/running -> done, then announce `scan_completed`. The only place that sets status=done.

    Returns False and sends nothing when the scan is not in a state that can complete (already done,
    failed), so each scan is announced at most once even if two callers race.
    """
    changed = Scan.objects.filter(pk=scan.pk, status__in=[Scan.Status.QUEUED, Scan.Status.RUNNING]).update(
        status=Scan.Status.DONE, error_message=None
    )
    if not changed:
        return False
    scan.status, scan.error_message = Scan.Status.DONE, None
    transaction.on_commit(lambda: _announce(scan))
    return True


def linked_task(scan: Scan, issue: Issue):
    """The task C created for this issue (same project + same fingerprint), or None.

    C's `tasks.Task` is looked up lazily so B does not import C's code (no import cycle, and B works
    before C is merged). Read-only; only the schema columns project_id / issue_fingerprint are used.
    """
    if scan.version_id is None or not issue.fingerprint:  # unfiled scans have no project, hence no tasks
        return None
    try:
        task_model = apps.get_model('tasks', 'Task')
    except LookupError:
        return None
    try:
        return task_model.objects.filter(project_id=scan.version.project_id, issue_fingerprint=issue.fingerprint).first()
    except FieldError:
        logger.warning('tasks.Task has no project_id / issue_fingerprint field; linked task skipped')
        return None


# --- requesting and filing scans (S1, P5) ------------------------------------------------------


class InvalidScanRequest(ValueError):
    """Message is meant to be shown to the user as is."""


def standard_for(user) -> str:
    """Standard a user's scans run with. user_settings.wcag_standard once A-07 exists; until then the schema default."""
    return DEFAULT_STANDARD


def check_filing_target(version, page) -> None:
    """The rule MySQL cannot hold as a CHECK (docs/db/README): version and page are both set and belong to one project."""
    if (version is None) != (page is None):
        raise InvalidScanRequest('version_id 와 page_id 는 함께 보내야 해요.')
    if version is not None and version.project_id != page.project_id:
        raise InvalidScanRequest('버전과 페이지가 서로 다른 프로젝트에 속해 있어요.')


def create_scan(user, target_url: str, version=None, page=None) -> Scan:
    """Queue a scan. `target_url` must already be normalized and checked (S1 does that)."""
    check_filing_target(version, page)
    return Scan.objects.create(
        version=version, page=page, target_url=target_url, scanned_by=user,
        wcag_standard=standard_for(user), viewport_width=VIEWPORT_WIDTH,
    )


def file_scan(scan: Scan, version, page) -> bool:
    """Move an unfiled scan into a project (P5). False when it was already filed (or filed meanwhile by someone else)."""
    if version is None or page is None:
        raise InvalidScanRequest('version_id 와 page_id 를 모두 보내야 해요.')
    check_filing_target(version, page)
    now = timezone.now()
    moved = Scan.objects.filter(pk=scan.pk, version__isnull=True).update(version=version, page=page, filed_at=now)
    if moved:
        scan.version, scan.page, scan.filed_at = version, page, now
    return bool(moved)


# --- the worker (B-09): queued -> running -> done | failed ---------------------------------------


def claim_next() -> Scan | None:
    """Take the oldest queued scan and mark it running. The conditional UPDATE is the lock: if another worker
    got it first nothing is updated and we try the next one (works the same on SQLite and MySQL)."""
    while (scan := Scan.objects.filter(status=Scan.Status.QUEUED).order_by('scan_id').first()) is not None:
        if Scan.objects.filter(pk=scan.pk, status=Scan.Status.QUEUED).update(status=Scan.Status.RUNNING):
            scan.status = Scan.Status.RUNNING
            return scan
    return None


def requeue_running() -> int:
    """For a worker that just started: scans still `running` were cut off by a crash or restart.
    ponytail: assumes a single worker (with several, this would grab scans another worker is scanning)."""
    return Scan.objects.filter(status=Scan.Status.RUNNING).update(status=Scan.Status.QUEUED)


def fail_scan(scan: Scan, message: str) -> bool:
    message = message[:ERROR_MESSAGE_MAX]
    changed = Scan.objects.filter(pk=scan.pk, status__in=[Scan.Status.QUEUED, Scan.Status.RUNNING]).update(
        status=Scan.Status.FAILED, error_message=message
    )
    if changed:
        scan.status, scan.error_message = Scan.Status.FAILED, message
    return bool(changed)


def save_result(scan: Scan, result: RunResult) -> None:
    """Issues, elements, screenshot and `done` in one transaction, so `scan_completed` goes out (after commit)
    only when everything it refers to is saved. A failure leaves no half result and no stray file."""
    drafts = parse_axe(result.raw, scan.target_url, page_height=result.page_height)
    screenshot = storage.save_screenshot(scan.pk, result.screenshot)
    snapshot = None
    if result.snapshot is not None:
        try:
            snapshot = storage.save_snapshot(scan.pk, result.snapshot)
        except OSError:  # the page copy is a bonus: failing to keep it must not fail the scan
            logger.exception('could not keep the page copy of scan %s', scan.pk)
    try:
        with transaction.atomic():
            scan.issues.all().delete()  # a re-run after a crash must not duplicate issues
            for d in drafts:
                issue = Issue.objects.create(
                    scan=scan, issue_no=d.issue_no, rule_id=d.rule_id, category=d.category, wcag_criterion=d.wcag_criterion,
                    severity=d.severity, title=d.title, description=d.description, fingerprint=d.fingerprint,
                )
                IssueElement.objects.bulk_create([
                    IssueElement(
                        issue=issue, pin_no=e.pin_no, css_selector=e.css_selector, html_snippet=e.html_snippet,
                        **dict(zip(('bbox_x', 'bbox_y', 'bbox_width', 'bbox_height'), e.bbox or (None,) * 4)),
                    )
                    for e in d.elements
                ])
            fields = {'screenshot_url': screenshot, 'page_height': result.page_height}
            if snapshot:  # a run without a new copy (e.g. a replay) keeps the scan's existing snapshot_url
                fields['snapshot_url'] = snapshot
            Scan.objects.filter(pk=scan.pk).update(**fields)
            for name, value in fields.items():
                setattr(scan, name, value)
            complete_scan(scan)
    except Exception:
        storage.delete(screenshot)
        if snapshot:
            storage.delete(snapshot)
        raise


def process(scan: Scan, run=None, replay_from=None) -> None:
    """Scan one claimed scan to the end. Never raises for a scan's own problems: they become `failed`
    with a message the user can read. `replay_from` = a page copy (zip) to scan instead of the live site."""
    run = run or run_scan  # looked up at call time so tests can swap the runner
    options = {'replay_from': replay_from} if replay_from is not None else {'record_snapshot': True}
    try:
        result = run(scan.target_url, scan.wcag_standard, viewport_width=scan.viewport_width, **options)
    except ScanFailed as e:
        fail_scan(scan, str(e))
        return
    except Exception:
        logger.exception('scan %s crashed', scan.pk)
        fail_scan(scan, '검사 중 알 수 없는 오류가 났어요. 잠시 후 다시 시도해 주세요.')
        return
    try:
        save_result(scan, result)
    except Exception:
        logger.exception('saving the result of scan %s failed', scan.pk)
        fail_scan(scan, '검사 결과를 저장하지 못했어요. 잠시 후 다시 시도해 주세요.')
    finally:
        result.discard()  # the temporary copy; the stored one lives under MEDIA_ROOT


# --- scanning a saved page copy again (B-11) ---------------------------------------------------


def rescan_from_snapshot(scan: Scan, run=None) -> Scan:
    """Scan the page copy saved with `scan` again, without the network, and return the new scan.

    The new scan is unfiled, belongs to the same user, has the same URL and standard, and keeps pointing at the
    same copy (snapshot_url). It runs right here (not through the queue) and ends `done` or `failed` like any scan.
    ponytail: if the process is killed mid-way the row stays `running`, and a worker restart would then queue it
    against the live site; acceptable for an on-demand tool, add a marker column if it ever matters.
    """
    if not scan.snapshot_url:
        raise InvalidScanRequest('이 검사에는 저장된 사본이 없어요.')
    copy = storage.resolve(scan.snapshot_url)
    if copy is None or not copy.is_file():
        raise InvalidScanRequest('저장된 사본 파일을 찾을 수 없어요.')
    again = Scan.objects.create(
        target_url=scan.target_url, scanned_by_id=scan.scanned_by_id, wcag_standard=scan.wcag_standard,
        viewport_width=scan.viewport_width, status=Scan.Status.RUNNING, snapshot_url=scan.snapshot_url,
    )
    process(again, run=run, replay_from=copy)
    return again


def compare_scans(before: Scan, after: Scan) -> dict:
    """Which problems (by fingerprint, shown as rule ids) two scans have in common and which only one has."""
    old = dict(Issue.objects.filter(scan=before).values_list('fingerprint', 'rule_id'))
    new = dict(Issue.objects.filter(scan=after).values_list('fingerprint', 'rule_id'))
    return {
        'same': sorted(old[f] for f in old.keys() & new.keys()),
        'only_before': sorted(old[f] for f in old.keys() - new.keys()),
        'only_after': sorted(new[f] for f in new.keys() - old.keys()),
    }
