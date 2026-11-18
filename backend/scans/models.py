from django.conf import settings
from django.db import models

# Tables follow docs/db/schema.sql (db_table, PK and column names).
# Not enforceable as CHECK in MySQL (columns used by cascading FKs) -> checked in scans.services:
#   scans.version / scans.page are both NULL or both set, and belong to the same project.


class Scan(models.Model):
    class Status(models.TextChoices):
        QUEUED = 'queued'
        RUNNING = 'running'
        DONE = 'done'
        FAILED = 'failed'

    scan_id = models.BigAutoField(primary_key=True)
    version = models.ForeignKey('projects.ProjectVersion', on_delete=models.CASCADE, null=True, blank=True, related_name='scans')
    page = models.ForeignKey('projects.ProjectPage', on_delete=models.CASCADE, null=True, blank=True, related_name='scans')
    target_url = models.CharField(max_length=700)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.QUEUED)
    scanned_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, db_column='scanned_by', related_name='+')
    wcag_standard = models.CharField(max_length=20)
    viewport_width = models.IntegerField()
    page_height = models.IntegerField(null=True, blank=True)
    screenshot_url = models.CharField(max_length=500, null=True, blank=True)
    snapshot_url = models.CharField(max_length=500, null=True, blank=True)
    error_message = models.CharField(max_length=500, null=True, blank=True)
    scanned_at = models.DateTimeField(auto_now_add=True)
    filed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'scans'
        constraints = [
            models.CheckConstraint(condition=models.Q(status__in=['queued', 'running', 'done', 'failed']), name='CK_scan_status'),
        ]


class Issue(models.Model):
    class Severity(models.TextChoices):
        CRITICAL = 'critical'
        SERIOUS = 'serious'
        MODERATE = 'moderate'
        MINOR = 'minor'

    issue_id = models.BigAutoField(primary_key=True)
    scan = models.ForeignKey(Scan, on_delete=models.CASCADE, related_name='issues')
    issue_no = models.IntegerField()
    rule_id = models.CharField(max_length=100)
    category = models.CharField(max_length=30)
    wcag_criterion = models.CharField(max_length=20, null=True, blank=True)
    severity = models.CharField(max_length=10, choices=Severity.choices)
    title = models.CharField(max_length=255)
    description = models.TextField()
    fingerprint = models.CharField(max_length=64, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'issues'
        constraints = [
            models.UniqueConstraint(fields=['scan', 'issue_no'], name='UQ_issue_no'),
            models.CheckConstraint(condition=models.Q(severity__in=['critical', 'serious', 'moderate', 'minor']), name='CK_issue_severity'),
        ]


class IssueElement(models.Model):
    element_id = models.BigAutoField(primary_key=True)
    issue = models.ForeignKey(Issue, on_delete=models.CASCADE, related_name='elements')
    pin_no = models.IntegerField()
    css_selector = models.CharField(max_length=500)
    html_snippet = models.TextField(null=True, blank=True)
    bbox_x = models.IntegerField(null=True, blank=True)
    bbox_y = models.IntegerField(null=True, blank=True)
    bbox_width = models.IntegerField(null=True, blank=True)
    bbox_height = models.IntegerField(null=True, blank=True)

    class Meta:
        db_table = 'issue_elements'


class IssueSuggestion(models.Model):
    suggestion_id = models.BigAutoField(primary_key=True)
    issue = models.ForeignKey(Issue, on_delete=models.CASCADE, related_name='suggestions')
    role = models.CharField(max_length=20)  # designer | developer
    content = models.TextField()
    code_snippet = models.TextField(null=True, blank=True)
    extra_data = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'issue_suggestions'
        constraints = [models.UniqueConstraint(fields=['issue', 'role'], name='UQ_suggestion_role')]
