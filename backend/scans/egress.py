"""Local forward proxy the scan browser is forced through -- the SSRF boundary.

Why a proxy and not a request hook: the browser follows redirects inside its network stack, so a hook never
sees the hops (a public page redirecting to http://169.254.169.254/ would get through). Here every connection
the browser opens, redirect hops, sub-resources and WebSockets included, arrives as a request to this proxy,
which resolves the name itself, refuses non-public addresses (scans.urlguard) and connects to the vetted IP
(so DNS cannot change between the check and the connection).

Speaks just enough HTTP proxy: CONNECT tunnels (https, wss) and plain `GET http://...` forwarding with
`Connection: close`. A refused or failed request is answered with a short text body and an
`X-Egress-Failure` header; `failure_for(url)` gives the runner the user-facing reason for one address.
"""
import logging
import socket
import socketserver
import threading
from urllib.parse import urlsplit

from .urlguard import BlockedUrl, vetted_addresses

logger = logging.getLogger(__name__)

HEAD_LIMIT = 64 * 1024
CONNECT_TIMEOUT = 10
IDLE_TIMEOUT = 60
FAILURE_HEADER = 'X-Egress-Failure'
NOT_FOUND = '사이트를 찾지 못했어요. 주소를 확인해 주세요.'
NO_CONNECTION = '사이트에 연결하지 못했어요. 주소를 확인해 주세요.'
DEFAULT_PORTS = {'http': 80, 'https': 443}
DROP_HEADERS = {'proxy-connection', 'proxy-authorization', 'connection', 'keep-alive'}  # hop-by-hop


def _read_head(sock: socket.socket) -> tuple[bytes, bytes]:
    """(request head without the blank line, any bytes that followed it). Empty head = bad / oversized."""
    data = b''
    while b'\r\n\r\n' not in data:
        chunk = sock.recv(8192)
        if not chunk or len(data) > HEAD_LIMIT:
            return b'', b''
        data += chunk
    head, _, rest = data.partition(b'\r\n\r\n')
    return head, rest


def _split_host_port(target: str, default_port: int) -> tuple[str, int]:
    """'example.com:443' / '[::1]:8443' / 'example.com' -> (host, port)."""
    if target.startswith('['):
        host, _, tail = target[1:].partition(']')
        return host, int(tail[1:]) if tail.startswith(':') else default_port
    host, sep, port = target.rpartition(':')
    return (host, int(port)) if sep and port.isdigit() else (target, default_port)


def _pipe(src: socket.socket, dst: socket.socket) -> None:
    try:
        while data := src.recv(65536):
            dst.sendall(data)
    except OSError:
        pass
    finally:
        try:
            dst.shutdown(socket.SHUT_WR)
        except OSError:
            pass


def _relay(a: socket.socket, b: socket.socket) -> None:
    other = threading.Thread(target=_pipe, args=(b, a), daemon=True)
    other.start()
    _pipe(a, b)
    other.join(timeout=IDLE_TIMEOUT)


class _Handler(socketserver.BaseRequestHandler):
    def handle(self):
        proxy: EgressProxy = self.server.proxy
        client = self.request
        client.settimeout(IDLE_TIMEOUT)
        try:
            self._serve(proxy, client)
        except (OSError, ValueError):
            pass  # client went away or sent garbage
        except Exception:
            logger.exception('egress proxy crashed on a request')
        finally:
            client.close()

    def _serve(self, proxy, client):
        head, rest = _read_head(client)
        if not head:
            return self._reply(client, 400, 'bad request', 'bad-request')
        request_line, *header_lines = head.decode('latin-1').split('\r\n')
        method, target, _version = request_line.split(' ', 2)
        if method.upper() == 'CONNECT':
            host, port = _split_host_port(target, 443)
        else:
            url = urlsplit(target)
            if url.scheme != 'http' or not url.hostname:
                return self._reply(client, 400, 'only absolute http:// requests are proxied', 'bad-request')
            host, port = url.hostname, url.port or 80

        try:
            addresses = proxy.policy(host, port)
        except BlockedUrl as e:
            return self._fail(proxy, client, 403, str(e), 'blocked', (host, port))
        if not addresses:
            return self._fail(proxy, client, 502, NOT_FOUND, 'dns', (host, port))
        upstream = self._connect(addresses, port)
        if upstream is None:
            return self._fail(proxy, client, 502, NO_CONNECTION, 'connect', (host, port))

        with upstream:
            if method.upper() == 'CONNECT':
                client.sendall(b'HTTP/1.1 200 Connection Established\r\n\r\n')
                if rest:
                    upstream.sendall(rest)
            else:
                path = (url.path or '/') + (f'?{url.query}' if url.query else '')
                kept = [h for h in header_lines if h.split(':', 1)[0].strip().lower() not in DROP_HEADERS]
                forwarded = '\r\n'.join([f'{method} {path} HTTP/1.1', *kept, 'Connection: close', '', ''])
                upstream.sendall(forwarded.encode('latin-1') + rest)
            upstream.settimeout(IDLE_TIMEOUT)
            _relay(client, upstream)

    @staticmethod
    def _connect(addresses, port):
        for address in addresses:
            try:
                return socket.create_connection((address, port), timeout=CONNECT_TIMEOUT)
            except OSError:
                continue
        return None

    def _fail(self, proxy, client, status, message, kind, target):
        proxy.failures.append(message)
        proxy.failed_targets.setdefault((target[0].lower(), target[1]), message)
        self._reply(client, status, message, kind)

    @staticmethod
    def _reply(client, status, message, kind):
        body = message.encode()
        reason = {400: 'Bad Request', 403: 'Forbidden', 502: 'Bad Gateway'}.get(status, 'Error')
        client.sendall(
            f'HTTP/1.1 {status} {reason}\r\nContent-Type: text/plain; charset=utf-8\r\n{FAILURE_HEADER}: {kind}\r\n'
            f'Content-Length: {len(body)}\r\nConnection: close\r\n\r\n'.encode() + body
        )


class EgressProxy:
    """    with EgressProxy() as proxy:   # then give proxy.url to the browser (bypass list: '<-loopback>')
    `policy(host, port) -> list[str]` returns the addresses to connect to or raises BlockedUrl
    (default: scans.urlguard.vetted_addresses; tests inject their own)."""

    def __init__(self, policy=vetted_addresses):
        self.policy = policy
        self.failures: list[str] = []  # user-facing reasons, in the order they happened
        self.failed_targets: dict[tuple[str, int], str] = {}  # (host, port) -> its first reason

    def failure_for(self, url: str) -> str | None:
        """Why the host of `url` was refused or unreachable, or None when it was not.

        Asked per address on purpose: the browser also makes requests of its own (update checks, sign-in), and
        one of those failing first must not be reported as the reason the page did not open."""
        parts = urlsplit(url)
        return self.failed_targets.get((parts.hostname or '', parts.port or DEFAULT_PORTS.get(parts.scheme)))

    def __enter__(self):
        self._server = socketserver.ThreadingTCPServer(('127.0.0.1', 0), _Handler)
        self._server.daemon_threads = True
        self._server.proxy = self
        self.url = f'http://127.0.0.1:{self._server.server_address[1]}'
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc):
        self._server.shutdown()
        self._server.server_close()
