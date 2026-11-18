"""Opens a page in a real Chrome, runs axe-core on it and takes a full-page screenshot.

Port of the frontend's dev scan (frontend/dev/inspectProxy.ts) for the server. Differences: the browser can
only reach the network through the egress proxy (scans.egress, the SSRF boundary), the screenshot is the whole
page (capped), and axe has a time limit. `raw` has the shape scans.parse.parse_axe expects.

ponytail: one fresh browser per scan (about a second to start) keeps scans isolated and the code short;
reuse one browser across scans if throughput ever matters.
"""
import logging
import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .egress import FAILURE_HEADER, EgressProxy
from .parse import MAX_NODES_PER_ISSUE
from .rules import axe_tags
from .urlguard import BlockedUrl, vetted_addresses

logger = logging.getLogger(__name__)

VIEWPORT_HEIGHT = 1093  # same capture ratio as the frontend (1440 x 1093)
GOTO_TIMEOUT_MS = 25_000
IDLE_WAIT_MS = 5_000  # most SPAs finish drawing within this after "load"
AXE_TIMEOUT_MS = 40_000
# ponytail: Chrome cannot render a screenshot much taller than this; elements below it get no bbox (schema: "outside capture")
MAX_PAGE_HEIGHT = 16_000
# ponytail: a copy bigger than this is not kept (the scan itself still succeeds); raise it or store copies elsewhere if needed
MAX_SNAPSHOT_BYTES = 50 * 1024 * 1024
MIN_ELEMENTS = 5  # fewer elements = an empty page, not "a page with no problems"
BLANK_PAGE = '페이지가 빈 화면으로 열려서 검사할 수 없었어요. 로그인이 필요한 페이지이거나 사이트가 외부 접근을 막고 있을 수 있어요.'
COPY_UNUSABLE = '저장된 사본으로 이 페이지를 열 수 없어요. 사본이 손상됐거나 이 주소가 사본에 없을 수 있어요.'

AXE_SOURCE = Path(__file__).parent / 'vendor' / 'axe.min.js'

# Runs inside the page. Same collection as the frontend; rects are page coordinates (scroll included).
PAGE_SCRIPT = """
async ({tags, maxNodes, timeoutMs}) => {
  window.scrollTo(0, 0)
  const timeout = new Promise((_, reject) => setTimeout(() => reject(new Error('axe-timeout')), timeoutMs))
  const r = await Promise.race([
    window.axe.run(document, {runOnly: {type: 'tag', values: tags}, resultTypes: ['violations']}),
    timeout,
  ])
  const rectOf = (target) => {
    try {
      const sel = target[0]
      if (typeof sel !== 'string') return null
      const el = document.querySelector(sel)
      if (!el) return null
      const b = el.getBoundingClientRect()
      if (!b.width && !b.height) return null
      return {x: b.left + window.scrollX, y: b.top + window.scrollY, w: b.width, h: b.height}
    } catch { return null }
  }
  return {
    url: location.href,
    title: document.title,
    passes: r.passes.length,
    incomplete: r.incomplete.length,
    textLength: document.body ? document.body.innerText.trim().length : 0,
    elementCount: document.body ? document.body.querySelectorAll('*').length : 0,
    viewport: {w: window.innerWidth, h: window.innerHeight},
    pageHeight: Math.max(document.documentElement.scrollHeight, document.body ? document.body.scrollHeight : 0),
    violations: r.violations.map(v => ({
      id: v.id, impact: v.impact, help: v.help, description: v.description, helpUrl: v.helpUrl, tags: v.tags,
      nodeCount: v.nodes.length,
      nodes: v.nodes.slice(0, maxNodes).map(n => ({
        target: n.target,
        html: String(n.html || '').slice(0, 300),
        failureSummary: String(n.failureSummary || '').slice(0, 500),
        rect: rectOf(n.target),
      })),
    })),
  }
}
"""


class ScanFailed(Exception):
    """The scan could not be done. The message is stored in scans.error_message and shown to the user."""


@dataclass
class RunResult:
    raw: dict  # axe result in the shape scans.parse.parse_axe reads
    screenshot: bytes  # PNG, viewport_width wide and page_height tall
    page_height: int
    snapshot: Path | None = None  # HAR zip of everything the page loaded (a temp file: the caller stores it, then discard())

    def discard(self) -> None:
        """Delete the temporary snapshot file (safe to call any time, also when there is none)."""
        if self.snapshot is not None:
            shutil.rmtree(self.snapshot.parent, ignore_errors=True)
            self.snapshot = None


@lru_cache(maxsize=1)
def axe_source() -> str:
    return AXE_SOURCE.read_text(encoding='utf-8')


def browser_channel() -> str | None:
    """'chrome' = the installed Google Chrome (default, like the frontend); set SCAN_BROWSER_CHANNEL= (empty)
    to use Playwright's own Chromium (`playwright install chromium`), e.g. on a server."""
    return os.environ.get('SCAN_BROWSER_CHANNEL', 'chrome') or None


def friendly_error(error: Exception) -> str:
    """Browser error -> a sentence for the user (same wording as the frontend's friendlyError)."""
    text = str(error)
    if 'ERR_NAME_NOT_RESOLVED' in text:
        return '사이트를 찾지 못했어요. 주소를 확인해 주세요.'
    if re.search(r'ERR_CONNECTION_REFUSED|ERR_CONNECTION_RESET|ERR_ADDRESS_UNREACHABLE|ERR_CONNECTION_CLOSED|ERR_EMPTY_RESPONSE', text):
        return '사이트에 연결하지 못했어요. 주소를 확인해 주세요.'
    if re.search(r'ERR_CERT|SSL', text):
        return '사이트 보안 인증서에 문제가 있어 열 수 없어요.'
    if 'axe-timeout' in text:  # before the generic "Timeout" below
        return '검사가 너무 오래 걸려서 멈췄어요. 페이지가 아주 크거나 무거울 수 있어요.'
    if re.search(r'Timeout', text, re.I):
        return f'페이지가 {GOTO_TIMEOUT_MS // 1000}초 안에 열리지 않았어요. 잠시 후 다시 시도해 주세요.'
    return (text.splitlines() or [''])[0][:200] or '검사하지 못했어요.'


def _offline(host, port):
    raise BlockedUrl('저장된 사본에 없는 주소예요.')


def run_scan(url: str, wcag_standard: str, *, viewport_width: int = 1440, policy=vetted_addresses,
             record_snapshot: bool = False, replay_from: Path | None = None) -> RunResult:
    """Scan `url`. Raises ScanFailed with a user-facing message for anything that is not a result.

    `policy(host, port)` decides where the browser may connect (see scans.egress); tests inject their own.
    `record_snapshot`: also keep a copy of the page (every response it loaded) in `result.snapshot`.
    `replay_from`: a copy made earlier; the page is then served from it and the network is not used at all."""
    if record_snapshot and replay_from is not None:
        raise ValueError('a replay does not record a new copy')
    if replay_from is not None:
        policy = _offline  # belt and braces: whatever the copy does not answer is refused, never fetched
    snapshot_dir = Path(tempfile.mkdtemp(prefix='a11y-snapshot-')) if record_snapshot else None
    try:
        result = _scan(url, wcag_standard, viewport_width, policy, snapshot_dir, replay_from)
    except BaseException:
        if snapshot_dir is not None:
            shutil.rmtree(snapshot_dir, ignore_errors=True)
        raise
    if snapshot_dir is not None and result.snapshot is None:  # nothing worth keeping was recorded
        shutil.rmtree(snapshot_dir, ignore_errors=True)
    return result


def _finish_snapshot(context, path: Path) -> Path | None:
    context.close()  # the HAR file is written when the context closes
    size = path.stat().st_size if path.exists() else 0
    if size > MAX_SNAPSHOT_BYTES:
        logger.warning('page copy is %s KiB (limit %s KiB), not kept', size // 1024, MAX_SNAPSHOT_BYTES // 1024)
        return None
    return path if size else None


def _scan(url, wcag_standard, viewport_width, policy, snapshot_dir, replay_from) -> RunResult:
    try:
        tags = axe_tags(wcag_standard)
    except ValueError as e:
        raise ScanFailed(str(e)) from None

    from playwright.sync_api import Error as PlaywrightError
    from playwright.sync_api import TimeoutError as PlaywrightTimeout
    from playwright.sync_api import sync_playwright

    with EgressProxy(policy) as proxy:
        hops: list[str] = []  # every address the page itself was sent to, redirects included

        def refusal() -> str | None:
            """The proxy's reason for the last hop it refused or could not reach (the browser's own background
            requests go through the proxy too; their failures say nothing about this page)."""
            return next((reason for hop in reversed(hops) if (reason := proxy.failure_for(hop))), None)

        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(
                    channel=browser_channel(), headless=True,
                    # Chrome normally skips proxies for localhost / 127.0.0.1. Playwright already undoes that when a proxy is
                    # set; '<-loopback>' is repeated here so the guarantee does not depend on Playwright's internals
                    # (test_loopback_does_not_skip_the_proxy fails if loopback ever bypasses the proxy)
                    proxy={'server': proxy.url, 'bypass': '<-loopback>'},
                    args=['--force-webrtc-ip-handling-policy=disable_non_proxied_udp'],  # no UDP side channel around the proxy
                )
                try:
                    # headless Chrome announces itself in the user agent and some sites refuse it (the frontend does the same)
                    user_agent = f'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{browser.version} Safari/537.36'
                    snapshot_path = snapshot_dir / 'snapshot.zip' if snapshot_dir is not None else None
                    context = browser.new_context(
                        viewport={'width': viewport_width, 'height': VIEWPORT_HEIGHT}, device_scale_factor=1,
                        locale='ko-KR', user_agent=user_agent,
                        bypass_csp=True,  # a page's CSP must not stop us from injecting axe
                        # HAR zip = responses + their bodies as files; 'minimal' leaves out cookies and timings we do not need
                        **({'record_har_path': str(snapshot_path), 'record_har_content': 'attach', 'record_har_mode': 'minimal'} if snapshot_path else {}),
                    )
                    if replay_from is not None:  # answer from the copy; what it does not contain is aborted
                        context.route_from_har(str(replay_from), not_found='abort')
                    page = context.new_page()
                    page.set_default_timeout(30_000)
                    page.on('request', lambda r: r.is_navigation_request() and r.frame == page.main_frame and hops.append(r.url))

                    response = page.goto(url, wait_until='load', timeout=GOTO_TIMEOUT_MS)
                    if response and response.headers.get(FAILURE_HEADER.lower()):  # the proxy refused / could not reach it
                        raise ScanFailed(refusal() or '사이트를 열지 못했어요.')
                    if response and response.status >= 400:
                        bot_hint = ' · 봇 접근을 막는 사이트일 수 있어요' if response.status == 403 else ''
                        raise ScanFailed(f'페이지를 불러오지 못했어요. (응답 코드 {response.status}{bot_hint})')
                    try:
                        page.wait_for_load_state('networkidle', timeout=IDLE_WAIT_MS)
                    except PlaywrightTimeout:
                        pass  # some pages never go idle; scan what is drawn
                    page.wait_for_timeout(500)

                    page.add_script_tag(content=axe_source())
                    raw = page.evaluate(PAGE_SCRIPT, {'tags': tags, 'maxNodes': MAX_NODES_PER_ISSUE, 'timeoutMs': AXE_TIMEOUT_MS})
                    if raw['elementCount'] < MIN_ELEMENTS:
                        raise ScanFailed(BLANK_PAGE)

                    page_height = min(max(raw['pageHeight'], VIEWPORT_HEIGHT), MAX_PAGE_HEIGHT)
                    screenshot = page.screenshot(type='png', full_page=True, clip={'x': 0, 'y': 0, 'width': viewport_width, 'height': page_height})
                    snapshot = _finish_snapshot(context, snapshot_path) if snapshot_path else None
                    return RunResult(raw=raw, screenshot=screenshot, page_height=page_height, snapshot=snapshot)
                finally:
                    browser.close()
        except ScanFailed:
            raise
        except PlaywrightTimeout:
            raise ScanFailed(refusal() or friendly_error(Exception('Timeout'))) from None
        except PlaywrightError as e:
            if replay_from is not None:  # the page, or the copy itself, could not be served from the file
                raise ScanFailed(COPY_UNUSABLE) from None
            if reason := refusal():  # e.g. the tunnel to an https site was refused: Chrome only says ERR_TUNNEL_CONNECTION_FAILED
                raise ScanFailed(reason) from None
            if re.search(r"Executable doesn't exist|distribution '.*' is not found|Failed to launch", str(e)):
                logger.error('scan browser could not start: %s', e)
                raise ScanFailed('검사 브라우저를 실행하지 못했어요. 잠시 후 다시 시도해 주세요.') from None
            raise ScanFailed(friendly_error(e)) from None
