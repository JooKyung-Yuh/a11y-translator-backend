"""Keeps the scan browser away from the server's own network (SSRF guard).

The server opens whatever URL a user types, so a request must never reach loopback, private networks,
link-local addresses (cloud metadata is 169.254.169.254) or other non-public ranges.
`check_url` is used twice: when a scan is requested (S1), and by the runner for every request the
browser makes -- redirects and sub-resources included.

ponytail: the name is resolved here and again by the browser, so a DNS answer that changes in between
(DNS rebinding) is not covered; upgrade path = give the browser the checked IP (host-resolver-rules) or
run it in a network namespace without access to internal addresses.
"""
import ipaddress
import re
import socket
from urllib.parse import unquote, urlsplit

from django.conf import settings


class BlockedUrl(ValueError):
    """Message is meant to be shown to the user as is."""


def allow_private_hosts() -> bool:
    """Development / tests only: lets the browser open localhost and private addresses."""
    return bool(getattr(settings, 'SCAN_ALLOW_PRIVATE_HOSTS', False))


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split('%')[0])  # drop an IPv6 zone id
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


_NUMBER = re.compile(r'0[xX][0-9a-fA-F]*|[0-9]+')


def _part(text: str) -> int | None:
    """One dot-separated piece of an IPv4 host as browsers read it: 0x.. hex, leading 0 octal, else decimal."""
    if not _NUMBER.fullmatch(text):
        return None
    try:
        if text[:2] in ('0x', '0X'):
            return int(text[2:] or '0', 16)
        return int(text[1:], 8) if len(text) > 1 and text[0] == '0' else int(text)
    except ValueError:  # e.g. "09": not valid octal, so not an IPv4 spelling
        return None


def browser_ipv4(host: str) -> str | None:
    """The address a browser opens for hosts like 2130706433, 0x7f.1, 0177.0.0.1 or 127.1 (WHATWG URL rules).

    getaddrinfo cannot be trusted for these (Windows does not decode them, so they would look like unknown
    names and slip through), hence the explicit decoding. None when the host is not an IPv4 spelling.
    """
    parts = host.split('.')
    if parts[-1] == '' and len(parts) > 1:  # "127.0.0.1." is the same address
        parts.pop()
    if not 1 <= len(parts) <= 4:
        return None
    numbers = [_part(p) for p in parts]
    if None in numbers or any(n > 255 for n in numbers[:-1]) or numbers[-1] >= 256 ** (5 - len(numbers)):
        return None
    value = numbers[-1] + sum(n * 256 ** (3 - i) for i, n in enumerate(numbers[:-1]))
    return str(ipaddress.IPv4Address(value))


def check_url(url: str) -> None:
    """Raises BlockedUrl unless `url` is http(s) and its host points only to public addresses.

    A name that does not resolve is let through: the browser reports "site not found" itself.
    """
    try:
        parts = urlsplit(url)
        hostname = parts.hostname
    except ValueError:  # e.g. a malformed [IPv6] bracket
        raise BlockedUrl('주소 형식이 올바르지 않아요.') from None
    if parts.scheme not in ('http', 'https') or not hostname:
        raise BlockedUrl('http 또는 https 주소만 검사할 수 있어요.')
    if parts.username is not None or parts.password is not None:
        raise BlockedUrl('주소에 아이디·비밀번호를 넣을 수 없어요.')
    try:  # what the browser will connect to: %-escapes decoded, 127。0。0。1 style dots and IDN folded to ASCII
        host = unquote(hostname).encode('idna').decode('ascii')
    except UnicodeError:
        raise BlockedUrl('주소 형식이 올바르지 않아요.') from None
    if allow_private_hosts():
        return
    private = BlockedUrl('내부망이나 이 서버 자신을 가리키는 주소는 검사할 수 없어요.')
    literal = host if ':' in host else browser_ipv4(host)  # IPv6 / IPv4 literals need no lookup
    if literal is not None:
        try:
            public = _is_public(literal)
        except ValueError:
            raise BlockedUrl('주소 형식이 올바르지 않아요.') from None
        if not public:
            raise private
        return
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return
    if not all(_is_public(info[4][0]) for info in infos):
        raise private
