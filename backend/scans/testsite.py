"""Tiny local servers for tests (not imported by production code)."""
import socket
import socketserver
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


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
