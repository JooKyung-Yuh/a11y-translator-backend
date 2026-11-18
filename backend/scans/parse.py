"""axe-core result -> issue / element drafts. Pure functions, no database.

`raw` has the shape the scan runner returns (same as the frontend's liveProxy ScanResult):
    {url, title, passes, incomplete, textLength, elementCount, viewport: {w, h},
     violations: [{id, impact, help, description, helpUrl, tags, nodeCount,
                   nodes: [{target, html, failureSummary, rect: {x, y, w, h} | None}]}]}
One axe violation = one issue; its nodes = the issue's elements.
"""
import math
from dataclasses import dataclass, field

from .fingerprint import fingerprint
from .rules import SEVERITY_ORDER, category_of, severity_of, texts_for, wcag_criterion_of

# ponytail: cap per issue so a rule failing on thousands of nodes can't flood the DB; raise or paginate if needed
MAX_NODES_PER_ISSUE = 50
HTML_SNIPPET_MAX = 300
SELECTOR_MAX = 500  # issue_elements.css_selector is VARCHAR(500)


@dataclass
class ElementDraft:
    pin_no: int  # running number over every element of the scan
    css_selector: str
    html_snippet: str | None
    bbox: tuple[int, int, int, int] | None  # x, y, width, height in page px; None = not on the capture


@dataclass
class IssueDraft:
    issue_no: int
    rule_id: str
    category: str
    wcag_criterion: str | None
    severity: str
    title: str
    description: str
    fingerprint: str
    elements: list[ElementDraft] = field(default_factory=list)


def selector_of(target: list) -> str:
    """axe target ['#app', ['iframe', 'a.x']] -> '#app iframe a.x'."""
    return ' '.join(' '.join(map(str, t)) if isinstance(t, list) else str(t) for t in target)


def _round(v: float) -> int:
    return math.floor(v + 0.5)  # like JS Math.round


def _bbox(rect: dict | None, viewport_w: int | None, page_height: int | None):
    """Page-pixel box, or None when the element has no box or lies outside the capture."""
    if not rect:
        return None
    x, y, w, h = (_round(rect[k]) for k in ('x', 'y', 'w', 'h'))
    if x + w <= 0 or y + h <= 0:
        return None
    if (page_height is not None and y >= page_height) or (viewport_w is not None and x >= viewport_w):
        return None
    return (x, y, w, h)


def parse_axe(raw: dict, page_url: str, *, page_height: int | None = None) -> list[IssueDraft]:
    viewport_w = (raw.get('viewport') or {}).get('w')
    ordered = sorted(raw['violations'], key=lambda v: SEVERITY_ORDER.index(severity_of(v.get('impact'))))  # stable
    issues: list[IssueDraft] = []
    pin = 0
    for no, v in enumerate(ordered, start=1):
        title, description = texts_for(v['id'], v.get('help', ''), v.get('description', ''))
        issue = IssueDraft(
            issue_no=no,
            rule_id=v['id'][:100],
            category=category_of(v['id']),
            wcag_criterion=wcag_criterion_of(v.get('tags', [])),
            severity=severity_of(v.get('impact')),
            title=title[:255],
            description=description,
            fingerprint=fingerprint(v['id'], page_url),
        )
        for node in v.get('nodes', [])[:MAX_NODES_PER_ISSUE]:
            pin += 1
            issue.elements.append(
                ElementDraft(
                    pin_no=pin,
                    css_selector=selector_of(node.get('target', []))[:SELECTOR_MAX],
                    html_snippet=(node.get('html') or '')[:HTML_SNIPPET_MAX] or None,
                    bbox=_bbox(node.get('rect'), viewport_w, page_height),
                )
            )
        issues.append(issue)
    return issues
