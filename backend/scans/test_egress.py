"""The egress proxy on its own (no browser): raw requests in, what reaches the network out."""
import socket
import threading
import time

from django.test import SimpleTestCase, override_settings

from .egress import FAILURE_HEADER, NO_CONNECTION, NOT_FOUND, EgressProxy
from .testsite import closed_port, serve, serve_echo
from .urlguard import PRIVATE, BlockedUrl


def talk(proxy, payload: bytes, *, expect_close=True, timeout=5) -> bytes:
    """Send raw bytes to the proxy, return everything it answers until it closes the connection."""
    with socket.create_connection(('127.0.0.1', int(proxy.url.rsplit(':', 1)[1])), timeout=timeout) as s:
        s.sendall(payload)
        out = b''
        try:
            while chunk := s.recv(65536):
                out += chunk
        except (socket.timeout, ConnectionResetError):
            pass
        return out


def local_only(*ports):
    """Policy for tests: connect to 127.0.0.1 on the given ports, refuse everything else."""

    def policy(host, port):
        if port not in ports:
            raise BlockedUrl(PRIVATE)
        return ['127.0.0.1']

    return policy


class ProxyBehaviourTests(SimpleTestCase):
    def proxy(self, policy):
        proxy = EgressProxy(policy)
        proxy.__enter__()
        self.addCleanup(proxy.__exit__)
        return proxy

    # --- plain http ----------------------------------------------------------------------------

    def test_forwards_an_allowed_http_request(self):
        base, origin = serve({'/x': (200, {}, b'hello from origin')}, self)
        port = int(base.rsplit(':', 1)[1])
        proxy = self.proxy(local_only(port))
        reply = talk(proxy, f'GET http://127.0.0.1:{port}/x?y=1 HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nProxy-Connection: keep-alive\r\nAccept: */*\r\n\r\n'.encode())
        self.assertTrue(reply.startswith(b'HTTP/1.0 200') or reply.startswith(b'HTTP/1.1 200'), reply[:60])
        self.assertTrue(reply.endswith(b'hello from origin'))
        self.assertEqual(origin.hits, ['/x?y=1'])  # origin-form path, as a server expects
        seen = {k.lower(): v for k, v in origin.headers_seen[0].items()}
        self.assertEqual((seen['connection'], seen['accept']), ('close', '*/*'))
        self.assertNotIn('proxy-connection', seen)
        self.assertEqual(proxy.failures, [])

    def test_refuses_a_blocked_http_request_without_connecting(self):
        base, origin = serve({'/': (200, {}, b'secret')}, self)
        port = int(base.rsplit(':', 1)[1])
        proxy = self.proxy(local_only())  # nothing allowed
        reply = talk(proxy, f'GET http://127.0.0.1:{port}/ HTTP/1.1\r\nHost: x\r\n\r\n'.encode())
        self.assertTrue(reply.startswith(b'HTTP/1.1 403'))
        self.assertIn(f'{FAILURE_HEADER}: blocked'.encode(), reply)
        self.assertIn(PRIVATE.encode(), reply)
        self.assertEqual((origin.hits, proxy.failures), ([], [PRIVATE]))

    def test_default_policy_refuses_private_literals(self):
        proxy = self.proxy(EgressProxy().policy)
        for target in ['10.0.0.5:80', '169.254.169.254:80', '127.0.0.1:80', '2130706433:80', '0x7f.1:80', '[::1]:80']:
            with self.subTest(target=target):
                reply = talk(proxy, f'GET http://{target}/ HTTP/1.1\r\nHost: x\r\n\r\n'.encode())
                self.assertTrue(reply.startswith(b'HTTP/1.1 403'), reply[:80])

    def test_big_response_arrives_intact(self):
        body = bytes(range(256)) * 4096  # 1 MiB
        base, _ = serve({'/big': (200, {'Content-Type': 'application/octet-stream'}, body)}, self)
        port = int(base.rsplit(':', 1)[1])
        reply = talk(self.proxy(local_only(port)), f'GET http://127.0.0.1:{port}/big HTTP/1.1\r\nHost: x\r\n\r\n'.encode())
        self.assertEqual(reply.partition(b'\r\n\r\n')[2], body)

    # --- CONNECT (https / wss) -----------------------------------------------------------------

    def test_connect_tunnels_bytes_both_ways(self):
        echo = serve_echo(self)
        proxy = self.proxy(local_only(echo))
        with socket.create_connection(('127.0.0.1', int(proxy.url.rsplit(':', 1)[1])), timeout=5) as s:
            s.sendall(f'CONNECT 127.0.0.1:{echo} HTTP/1.1\r\nHost: 127.0.0.1:{echo}\r\n\r\n'.encode())
            self.assertTrue(s.recv(4096).startswith(b'HTTP/1.1 200 Connection Established'))
            s.sendall(b'ping')
            self.assertEqual(s.recv(4096), b'ping')
            s.sendall(b'again')
            self.assertEqual(s.recv(4096), b'again')

    def test_connect_to_a_blocked_address_is_refused(self):
        echo = serve_echo(self)
        proxy = self.proxy(local_only())
        reply = talk(proxy, f'CONNECT 127.0.0.1:{echo} HTTP/1.1\r\nHost: x\r\n\r\n'.encode())
        self.assertTrue(reply.startswith(b'HTTP/1.1 403'))
        self.assertEqual(proxy.failures, [PRIVATE])

    def test_connect_ipv6_literal_target_is_parsed(self):
        seen = []
        proxy = self.proxy(lambda host, port: (seen.append((host, port)), [])[1])
        talk(proxy, b'CONNECT [2606:4700:4700::1111]:8443 HTTP/1.1\r\n\r\n')
        talk(proxy, b'CONNECT example.com HTTP/1.1\r\n\r\n')  # no port -> 443
        self.assertEqual(seen, [('2606:4700:4700::1111', 8443), ('example.com', 443)])

    def test_policy_gets_host_and_port_of_http_requests(self):
        seen = []
        proxy = self.proxy(lambda host, port: (seen.append((host, port)), [])[1])
        talk(proxy, b'GET http://example.com/a HTTP/1.1\r\n\r\n')
        talk(proxy, b'GET http://example.com:8080/b HTTP/1.1\r\n\r\n')
        self.assertEqual(seen, [('example.com', 80), ('example.com', 8080)])

    # --- failures ------------------------------------------------------------------------------

    def test_unresolvable_name(self):
        proxy = self.proxy(lambda host, port: [])
        reply = talk(proxy, b'GET http://nowhere.invalid/ HTTP/1.1\r\n\r\n')
        self.assertTrue(reply.startswith(b'HTTP/1.1 502'))
        self.assertIn(f'{FAILURE_HEADER}: dns'.encode(), reply)
        self.assertEqual(proxy.failures, [NOT_FOUND])

    def test_connection_refused(self):
        port = closed_port()
        proxy = self.proxy(local_only(port))
        reply = talk(proxy, f'GET http://127.0.0.1:{port}/ HTTP/1.1\r\n\r\n'.encode())
        self.assertTrue(reply.startswith(b'HTTP/1.1 502'))
        self.assertEqual(proxy.failures, [NO_CONNECTION])

    def test_failure_is_reported_for_the_address_that_failed(self):
        """An unrelated request failing first (e.g. Chrome's own background traffic) must not hide the real reason."""
        port = closed_port()
        proxy = self.proxy(local_only(port))
        talk(proxy, f'CONNECT 127.0.0.1:{port} HTTP/1.1\r\n\r\n'.encode())  # allowed, but nobody listens
        talk(proxy, b'GET http://127.0.0.1:2/ HTTP/1.1\r\n\r\n')  # refused by the policy
        self.assertEqual(proxy.failures, [NO_CONNECTION, PRIVATE])
        self.assertEqual(proxy.failure_for('http://127.0.0.1:2/page'), PRIVATE)
        self.assertEqual(proxy.failure_for(f'https://127.0.0.1:{port}/'), NO_CONNECTION)
        self.assertIsNone(proxy.failure_for('http://127.0.0.1:3/'))

    def test_garbage_does_not_hurt_the_proxy(self):
        base, _ = serve({'/ok': (200, {}, b'fine')}, self)
        port = int(base.rsplit(':', 1)[1])
        proxy = self.proxy(local_only(port))
        self.assertTrue(talk(proxy, b'GET /relative HTTP/1.1\r\n\r\n').startswith(b'HTTP/1.1 400'))
        self.assertTrue(talk(proxy, b'GET https://example.com/ HTTP/1.1\r\n\r\n').startswith(b'HTTP/1.1 400'))
        for junk in [b'', b'\x00\xff\xfe garbage \r\n\r\n', b'NOT HTTP AT ALL\r\n\r\n', b'CONNECT :::: HTTP/1.1\r\n\r\n', b'CONNECT host:notaport HTTP/1.1\r\n\r\n',
                     b'GET http://[bad/ HTTP/1.1\r\n\r\n', b'A' * 100_000]:
            with self.subTest(junk=junk[:20]):
                talk(proxy, junk, timeout=1)  # must answer or close, never hang or crash
        reply = talk(proxy, f'GET http://127.0.0.1:{port}/ok HTTP/1.1\r\nHost: x\r\n\r\n'.encode())
        self.assertTrue(reply.endswith(b'fine'))  # still serving afterwards

    def test_many_parallel_requests(self):
        base, origin = serve({'/p': (200, {}, b'ok')}, self)
        port = int(base.rsplit(':', 1)[1])
        proxy = self.proxy(local_only(port))
        results = []
        threads = [threading.Thread(target=lambda: results.append(talk(proxy, f'GET http://127.0.0.1:{port}/p HTTP/1.1\r\n\r\n'.encode()))) for _ in range(30)]
        [t.start() for t in threads]
        [t.join(timeout=20) for t in threads]
        self.assertEqual(len(results), 30)
        self.assertTrue(all(r.endswith(b'ok') for r in results))
        self.assertEqual(len(origin.hits), 30)

    def test_stops_cleanly(self):
        with EgressProxy(local_only()) as proxy:
            url = proxy.url
        time.sleep(0.1)
        with self.assertRaises(OSError):
            socket.create_connection(('127.0.0.1', int(url.rsplit(':', 1)[1])), timeout=1)


class DefaultPolicyIsStrictTests(SimpleTestCase):
    def test_setting_off_by_default(self):
        with EgressProxy() as proxy:
            reply = talk(proxy, b'GET http://127.0.0.1:9/ HTTP/1.1\r\n\r\n')
        self.assertTrue(reply.startswith(b'HTTP/1.1 403'))

    @override_settings(SCAN_ALLOW_PRIVATE_HOSTS=True)
    def test_development_setting_opens_it(self):
        base, origin = serve({'/': (200, {}, b'dev')}, self)
        with EgressProxy() as proxy:
            reply = talk(proxy, f'GET {base}/ HTTP/1.1\r\nHost: x\r\n\r\n'.encode())
        self.assertTrue(reply.endswith(b'dev'))
        self.assertEqual(origin.hits, ['/'])
