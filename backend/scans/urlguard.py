"""Decides which addresses a scan may reach (SSRF guard): only public internet, never the server's own network.

The server opens whatever URL a user types, so a request must never reach loopback, private networks,
link-local addresses (cloud metadata is 169.254.169.254) or other non-public ranges.

Two users of this module:
  * `check_url`        -- S1 rejects a bad URL up front (early, friendly feedback).
  * `vetted_addresses` -- the egress proxy (scans.egress) that the scan browser is forced through. That is
    the real boundary: it sees every request incl. each redirect hop and sub-resource, and it connects to the
    addresses returned here, so a DNS answer cannot change between the check and the connection.
"""
import ipaddress
import re
import socket
from urllib.parse import unquote, urlsplit

from django.conf import settings


class BlockedUrl(ValueError):
    """Message is meant to be shown to the user as is."""


PRIVATE = '내부망이나 이 서버 자신을 가리키는 주소는 검사할 수 없어요.'
BAD_FORMAT = '주소 형식이 올바르지 않아요.'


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


def vetted_addresses(host: str, port: int | None = None) -> list[str]:
    """Addresses the browser may connect to for `host`. Raises BlockedUrl; [] when the name does not resolve.

    `host` is canonicalised the way a browser does it (%-escapes, 127。0。0。1 style dots, IDN, odd IPv4
    spellings). With SCAN_ALLOW_PRIVATE_HOSTS (development) any address is allowed.
    """
    try:
        host = unquote(host).encode('idna').decode('ascii')
    except UnicodeError:
        raise BlockedUrl(BAD_FORMAT) from None
    literal = host if ':' in host else browser_ipv4(host)  # IPv6 / IPv4 literals need no lookup
    if literal is not None:
        try:
            public = _is_public(literal)
        except ValueError:
            raise BlockedUrl(BAD_FORMAT) from None
        if not public and not allow_private_hosts():
            raise BlockedUrl(PRIVATE)
        return [literal]
    try:
        infos = socket.getaddrinfo(host, port)
    except (socket.gaierror, UnicodeError):
        return []
    addresses = list(dict.fromkeys(info[4][0] for info in infos))
    if not allow_private_hosts() and not all(_is_public(a) for a in addresses):  # one private answer is enough to refuse
        raise BlockedUrl(PRIVATE)
    return addresses


def check_url(url: str) -> None:
    """Raises BlockedUrl unless `url` is http(s) and its host points only to public addresses.

    A name that does not resolve is let through: the browser reports "site not found" itself.
    """
    try:
        parts = urlsplit(url)
        hostname = parts.hostname
    except ValueError:  # e.g. a malformed [IPv6] bracket
        raise BlockedUrl(BAD_FORMAT) from None
    if parts.scheme not in ('http', 'https') or not hostname:
        raise BlockedUrl('http 또는 https 주소만 검사할 수 있어요.')
    if parts.username is not None or parts.password is not None:
        raise BlockedUrl('주소에 아이디·비밀번호를 넣을 수 없어요.')
    vetted_addresses(hostname)
