"""Test support for the scan modules (not imported by production code): tiny local servers, fake scan
results, PNG helpers and a Chrome availability probe."""
import json
import socket
import socketserver
import struct
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from django.test import override_settings

from .runner import RunResult

# a valid 1x1 PNG
PNG = bytes.fromhex('89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d4944415478da63f8ffff3f0005fe02fea7d6f8a30000000049454e44ae426082')
RAW = json.loads((Path(__file__).parent / 'testdata' / 'axe_raw_sample.json').read_text(encoding='utf-8'))


def fake_run(calls=None, result=None, kwargs=None):
    """A stand-in for runner.run_scan that returns the sample axe result without a browser.
    `calls` collects (url, standard, viewport_width), `kwargs` the other keyword arguments of each call."""

    def run(url, standard, *, viewport_width, **extra):
        if calls is not None:
            calls.append((url, standard, viewport_width))
        if kwargs is not None:
            kwargs.append(extra)
        return result or RunResult(raw=RAW, screenshot=PNG, page_height=2400)

    return run


def png_size(data: bytes) -> tuple[int, int]:
    assert data[:8] == b'\x89PNG\r\n\x1a\n', 'not a PNG'
    return struct.unpack('>II', data[16:24])


def chrome_available() -> bool:
    try:
        from playwright.sync_api import sync_playwright

        from .runner import browser_channel

        with sync_playwright() as p:
            p.chromium.launch(channel=browser_channel(), headless=True).close()
        return True
    except Exception:
        return False


class RealBrowserMixin:
    """Skips the test class when this machine has no Chrome / Chromium for Playwright (checked once the class runs)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not chrome_available():
            raise unittest.SkipTest('no Chrome / Chromium for Playwright on this machine')


class MediaMixin:
    """Points MEDIA_ROOT at a temp folder for the test; `self.root` is that folder."""

    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()  # scans.storage hands out resolved paths (macOS: /var -> /private/var)
        override = override_settings(MEDIA_ROOT=str(self.root))
        override.enable()
        self.addCleanup(override.disable)

    def screenshot_path(self, scan):
        return self.root / 'scans' / str(scan.pk) / 'screenshot.png'


class Handler(BaseHTTPRequestHandler):
    """Serves server.routes: {path: (status, headers, body) | callable -> that}. Records hits and request headers."""

    def do_GET(self):
        self.server.hits.append(self.path)
        self.server.headers_seen.append(dict(self.headers))
        route = self.server.routes.get(self.path.split('?')[0])
        status, headers, body = (route() if callable(route) else route) if route else (404, {}, b'not found')
        self.send_response(status)
        for k, v in {'Content-Type': 'text/html; charset=utf-8', **headers}.items():
            self.send_header(k, v)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def serve(routes: dict, case: unittest.TestCase):
    """Start a web server on 127.0.0.1; returns (base_url, server). Stopped when the test ends."""
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = True
    server.routes, server.hits, server.headers_seen = routes, [], []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    case.addCleanup(lambda: (server.shutdown(), server.server_close()))
    return f'http://127.0.0.1:{server.server_address[1]}', server


def serve_echo(case: unittest.TestCase) -> int:
    """TCP server that sends back whatever it receives. Returns its port."""

    class Echo(socketserver.BaseRequestHandler):
        def handle(self):
            while data := self.request.recv(4096):
                self.request.sendall(data)

    server = socketserver.ThreadingTCPServer(('127.0.0.1', 0), Echo)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    case.addCleanup(lambda: (server.shutdown(), server.server_close()))
    return server.server_address[1]


def closed_port() -> int:
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]
