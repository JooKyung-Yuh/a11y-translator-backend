"""URL rules shared by project pages (P4) and scans (S1).

Same result as the frontend's `normalizeUrl` (shared/api/url.ts) so that the same address is the same
value on both sides (UNIQUE(project_id, url) depends on it). Server-side extras: no credentials in the URL.
"""
import re
from urllib.parse import quote, urlsplit

DEFAULT_PORTS = {'http': 80, 'https': 443}
_SCHEME = re.compile(r'^[a-z][a-z\d+.-]*://', re.I)
_HOST = re.compile(r'^[a-z0-9_-]+(\.[a-z0-9_-]+)*\.?$')
# Characters JS `new URL()` leaves as they are (everything else printable gets %-encoded): checked against Node.
PATH_SAFE = "!$%&'()*+,-./:;=@[]_|~"
QUERY_SAFE = "!$%&()*+,-./:;=?@[\\]^_`{|}~"


class InvalidUrl(ValueError):
    """Message is meant to be shown to the user as is."""


def _resolve_dots(path: str) -> str:
    out: list[str] = []
    for seg in path.split('/')[1:]:
        if seg == '..':
            if out:
                out.pop()
        elif seg != '.':
            out.append(seg)
    if path.endswith(('/.', '/..')):
        out.append('')
    return '/' + '/'.join(out)


def normalize_url(raw: str) -> str:
    """'example.com/' -> 'https://example.com'. Raises InvalidUrl."""
    raw = (raw or '').strip()
    if not raw:
        raise InvalidUrl('검사할 페이지 주소를 입력해 주세요.')
    bad_format = InvalidUrl('주소 형식이 올바르지 않아요. 예: https://example.com')

    try:
        parts = urlsplit(raw if _SCHEME.match(raw) else f'https://{raw}')
        port = parts.port
        host = parts.hostname
    except ValueError:
        raise bad_format from None
    if parts.scheme not in DEFAULT_PORTS:
        raise InvalidUrl('http 또는 https 로 시작하는 주소만 검사할 수 있어요.')
    if not host:
        raise bad_format
    try:
        host = host.encode('idna').decode('ascii').lower()
    except UnicodeError:
        raise bad_format from None
    if not _HOST.match(host):
        raise bad_format
    if '.' not in host and host != 'localhost':
        raise InvalidUrl('도메인을 확인해 주세요. 예: example.com')
    if parts.username is not None or parts.password is not None:
        raise InvalidUrl('주소에 아이디·비밀번호를 넣을 수 없어요.')

    netloc = host if port in (None, DEFAULT_PORTS[parts.scheme]) else f'{host}:{port}'
    path = quote(_resolve_dots((parts.path or '/').replace('\\', '/')), safe=PATH_SAFE)
    query = f'?{quote(parts.query, safe=QUERY_SAFE)}' if parts.query or raw.split('#')[0].endswith('?') else ''
    url = f'{parts.scheme}://{netloc}{path}{query}'
    return url[:-1] if url.endswith('/') else url  # frontend drops one trailing "/" (never leaves "https:/")


def page_key(url: str) -> str:
    """Identity of a page inside a site: origin + path (no trailing "/") + query. Used by fingerprints."""
    parts = urlsplit(normalize_url(url))
    return f'{parts.scheme}://{parts.netloc}{parts.path.rstrip("/") or "/"}' + (f'?{parts.query}' if parts.query else '')
