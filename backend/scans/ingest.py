"""Turn an axe-core result into issues / elements / suggestions."""
import hashlib
from urllib.parse import urlsplit

from django.db import transaction

from .models import Issue, IssueElement, IssueSuggestion

SEVERITIES = {'critical', 'serious', 'moderate', 'minor'}
CATEGORY_BY_RULE = {
    'color-contrast': 'color_contrast', 'color-contrast-enhanced': 'color_contrast', 'link-in-text-block': 'color_contrast',
    'image-alt': 'alt_text', 'input-image-alt': 'alt_text', 'role-img-alt': 'alt_text', 'svg-img-alt': 'alt_text',
    'area-alt': 'alt_text', 'object-alt': 'alt_text', 'image-redundant-alt': 'alt_text',
    'label': 'form_label', 'label-title-only': 'form_label', 'select-name': 'form_label',
    'form-field-multiple-labels': 'form_label', 'input-button-name': 'form_label', 'button-name': 'form_label',
    'tabindex': 'keyboard', 'scrollable-region-focusable': 'keyboard', 'focus-order-semantics': 'keyboard',
    'accesskeys': 'keyboard', 'nested-interactive': 'keyboard', 'frame-focusable-content': 'keyboard',
}


def category_for(rule_id):
    return CATEGORY_BY_RULE.get(rule_id, 'other')


def wcag_criterion(tags):
    """'wcag143' -> '1.4.3' (first success-criterion tag)."""
    for t in tags or []:
        digits = t[4:] if t.startswith('wcag') else ''
        if digits.isdigit() and len(digits) >= 3:
            return f'{digits[0]}.{digits[1]}.{digits[2:]}'
    return None


def fingerprint(url, rule_id):
    """Same rule on the same page -> same fingerprint across scans (query string ignored)."""
    parts = urlsplit(url)
    key = f'{parts.netloc}{parts.path.rstrip("/") or "/"}|{rule_id}'
    return hashlib.sha256(key.encode()).hexdigest()


@transaction.atomic
def ingest_axe_result(scan, axe_result, boxes=None):
    """axe_result: dict with 'violations'. boxes: {selector: (x, y, w, h)} measured by the runner."""
    scan.issues.all().delete()
    boxes = boxes or {}
    pin = 0
    for no, v in enumerate(axe_result.get('violations', []), start=1):
        rule_id = v['id']
        issue = Issue.objects.create(
            scan=scan, issue_no=no, rule_id=rule_id, category=category_for(rule_id),
            wcag_criterion=wcag_criterion(v.get('tags')),
            severity=v.get('impact') if v.get('impact') in SEVERITIES else 'minor',
            title=(v.get('help') or rule_id)[:255], description=v.get('description') or '',
            fingerprint=fingerprint(scan.target_url, rule_id),
        )
        first_html, first_summary = None, None
        for node in v.get('nodes', []):
            pin += 1
            selector = ' '.join(str(t) for t in node.get('target', [])) or 'unknown'
            box = boxes.get(selector)
            IssueElement.objects.create(
                issue=issue, pin_no=pin, css_selector=selector[:500], html_snippet=node.get('html'),
                bbox_x=box[0] if box else None, bbox_y=box[1] if box else None,
                bbox_width=box[2] if box else None, bbox_height=box[3] if box else None,
            )
            first_html = first_html or node.get('html')
            first_summary = first_summary or node.get('failureSummary')
        # template suggestions (stand-in for AI explanations)
        IssueSuggestion.objects.create(
            issue=issue, role='designer',
            content=f"{v.get('help', '')}. {v.get('description', '')}".strip(),
            extra_data={'help_url': v.get('helpUrl')},
        )
        IssueSuggestion.objects.create(
            issue=issue, role='developer',
            content=first_summary or v.get('description') or '', code_snippet=first_html,
            extra_data={'help_url': v.get('helpUrl'), 'rule_id': rule_id},
        )
    return scan.issues.count()
