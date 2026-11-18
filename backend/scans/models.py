from django.conf import settings
from django.db import models

STATUSES = ['queued', 'running', 'done', 'failed']
SEVERITIES = ['critical', 'serious', 'moderate', 'minor']


class Scan(models.Model):
    version = models.ForeignKey('projects.ProjectVersion', on_delete=models.CASCADE, null=True, blank=True, related_name='scans')
    page = models.ForeignKey('projects.ProjectPage', on_delete=models.CASCADE, null=True, blank=True, related_name='scans')
    target_url = models.CharField(max_length=700)
    status = models.CharField(max_length=10, choices=[(s, s) for s in STATUSES], default='queued')
    scanned_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, db_column='scanned_by', related_name='scans')
    wcag_standard = models.CharField(max_length=20, default='wcag_2_1_aa')
    viewport_width = models.IntegerField(default=1440)
    page_height = models.IntegerField(null=True, blank=True)
    screenshot_url = models.CharField(max_length=500, null=True, blank=True)
    snapshot_url = models.CharField(max_length=500, null=True, blank=True)
    error_message = models.CharField(max_length=500, null=True, blank=True)
    scanned_at = models.DateTimeField(auto_now_add=True)
    filed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'scans'
        indexes = [models.Index(fields=['scanned_by', 'version'], name='ix_scans_inbox')]
        constraints = [models.CheckConstraint(condition=models.Q(status__in=STATUSES), name='ck_scan_status')]

    @property
    def project(self):
        """Owning project, or None while the scan is unfiled."""
        return self.version.project if self.version_id else None


class Issue(models.Model):
    scan = models.ForeignKey(Scan, on_delete=models.CASCADE, related_name='issues')
    issue_no = models.IntegerField()
    rule_id = models.CharField(max_length=100)
    category = models.CharField(max_length=30)
    wcag_criterion = models.CharField(max_length=20, null=True, blank=True)
    severity = models.CharField(max_length=10)
    title = models.CharField(max_length=255)
    description = models.TextField()
    fingerprint = models.CharField(max_length=64, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'issues'
        ordering = ['issue_no']
        constraints = [
            models.UniqueConstraint(fields=['scan', 'issue_no'], name='uq_issue_no'),
            models.CheckConstraint(condition=models.Q(severity__in=SEVERITIES), name='ck_issue_severity'),
        ]


class IssueElement(models.Model):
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
        ordering = ['pin_no']


class IssueSuggestion(models.Model):
    issue = models.ForeignKey(Issue, on_delete=models.CASCADE, related_name='suggestions')
    role = models.CharField(max_length=20)
    content = models.TextField()
    code_snippet = models.TextField(null=True, blank=True)
    extra_data = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'issue_suggestions'
        constraints = [models.UniqueConstraint(fields=['issue', 'role'], name='uq_suggestion_role')]
