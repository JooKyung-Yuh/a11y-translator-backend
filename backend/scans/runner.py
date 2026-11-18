"""Run one accessibility scan: Playwright (Chromium) + axe-core."""
import json
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

from .ingest import ingest_axe_result
from .models import Scan
from .signals import scan_completed

AXE_JS = Path(__file__).parent / 'vendor' / 'axe.min.js'
WCAG_TAGS = {
    'wcag_2_0_a': ['wcag2a'], 'wcag_2_0_aa': ['wcag2a', 'wcag2aa'],
    'wcag_2_1_a': ['wcag2a', 'wcag21a'], 'wcag_2_1_aa': ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'],
    'wcag_2_2_aa': ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'],
}

BOXES_JS = """(selectors) => { const out = {};
  for (const s of selectors) { try { const el = document.querySelector(s); if (!el) continue;
    const r = el.getBoundingClientRect();
    out[s] = [Math.round(r.x + scrollX), Math.round(r.y + scrollY), Math.round(r.width), Math.round(r.height)];
  } catch (e) {} } return out; }"""


def _browse(scan):
    from playwright.sync_api import sync_playwright  # imported lazily: tests don't need a browser
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={'width': scan.viewport_width, 'height': 900})
            page.goto(scan.target_url, wait_until='load', timeout=settings.SCAN_TIMEOUT_MS)
            page.add_script_tag(path=str(AXE_JS))
            tags = WCAG_TAGS.get(scan.wcag_standard, WCAG_TAGS['wcag_2_1_aa'])
            result = page.evaluate('(tags) => axe.run(document, {runOnly: {type: "tag", values: tags}})', tags)
            selectors = [' '.join(map(str, n.get('target', []))) for v in result['violations'] for n in v['nodes']]
            boxes = page.evaluate(BOXES_JS, selectors)
            height = page.evaluate('document.documentElement.scrollHeight')
            png = page.screenshot(full_page=True)
            html = page.content()
        finally:
            browser.close()
    return result, boxes, height, png, html


def run_scan(scan_id):
    scan = Scan.objects.get(pk=scan_id)
    scan.status = 'running'
    scan.save(update_fields=['status'])
    try:
        result, boxes, height, png, html = _browse(scan)
        shot = default_storage.save(f'scans/{scan.id}/screenshot.png', ContentFile(png))
        snap = default_storage.save(f'scans/{scan.id}/snapshot.html', ContentFile(html.encode()))
        default_storage.save(f'scans/{scan.id}/axe.json', ContentFile(json.dumps(result).encode()))
        ingest_axe_result(scan, result, boxes)
        scan.screenshot_url, scan.snapshot_url, scan.page_height = shot, snap, height
        scan.status, scan.error_message = 'done', None
        scan.save(update_fields=['screenshot_url', 'snapshot_url', 'page_height', 'status', 'error_message'])
    except Exception as exc:  # any browser/network failure ends the scan as failed
        scan.status, scan.error_message = 'failed', f'{type(exc).__name__}: {exc}'[:500]
        scan.save(update_fields=['status', 'error_message'])
        return scan
    scan_completed.send(sender=Scan, scan=scan)
    return scan
