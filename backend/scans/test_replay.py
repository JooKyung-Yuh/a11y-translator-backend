"""Scanning a saved page copy again: same page, no network."""
import json
import struct
from pathlib import Path

from django.test import SimpleTestCase, override_settings

from .runner import COPY_UNUSABLE, ScanFailed, run_scan
from .test_snapshot import GIF, ROUTES, SHOP
from .testsite import RealBrowserMixin, png_size, serve


def stop(server):
    server.shutdown()
    server.server_close()


def findings(result):
    """What a scan found, in a comparable form: (rule, selectors) per violation, plus title and size."""
    return (
        sorted((v['id'], sorted(n['target'][0] for n in v['nodes'])) for v in result.raw['violations']),
        result.raw['title'], result.page_height, png_size(result.screenshot),
    )


@override_settings(SCAN_ALLOW_PRIVATE_HOSTS=True)  # the test site lives on 127.0.0.1
class ReplayTests(RealBrowserMixin, SimpleTestCase):
    def record(self, routes=None, path='/'):
        base, server = serve(dict(routes or ROUTES), self)
        original = run_scan(base + path, 'wcag_2_1_aa', record_snapshot=True)
        self.addCleanup(original.discard)
        return base, server, original

    def test_the_page_comes_back_after_the_site_is_gone(self):
        base, server, original = self.record()
        stop(server)  # nothing listens on that port any more
        again = run_scan(base + '/', 'wcag_2_1_aa', replay_from=original.snapshot)
        self.assertEqual(findings(again), findings(original))
        late = [n['target'][0] for v in again.raw['violations'] if v['id'] == 'image-alt' for n in v['nodes']]
        self.assertEqual(sorted(late), ['#early', '#late'])  # '#late' only exists because /data.json was answered from the copy

    def test_a_replay_sends_nothing_to_the_live_site(self):
        base, server, original = self.record()
        hits_before = list(server.hits)
        run_scan(base + '/', 'wcag_2_1_aa', replay_from=original.snapshot)
        self.assertEqual(server.hits, hits_before)

    def test_changes_to_the_site_do_not_show_in_the_replay(self):
        base, server, original = self.record()
        server.routes['/'] = (200, {}, b'<!doctype html><html lang="en"><head><title>New design</title></head><body><h1>Redesigned</h1>'
                                       b'<p>All the old problems are fixed and this text is long enough to count as a page.</p>'
                                       b'<ul><li>One</li><li>Two</li><li>Three</li></ul></body></html>')
        live = run_scan(base + '/', 'wcag_2_1_aa')
        again = run_scan(base + '/', 'wcag_2_1_aa', replay_from=original.snapshot)
        self.assertEqual(live.raw['title'], 'New design')
        self.assertNotEqual(findings(live), findings(original))  # the live site really is different now
        self.assertEqual(findings(again), findings(original))  # the copy is not

    def test_requests_the_copy_never_saw_are_not_sent(self):
        page = SHOP.replace(b'</body>', b"<script>fetch('/dyn?t=' + Date.now()).catch(() => {})</script></body>")
        base, server, original = self.record({**ROUTES, '/': (200, {}, page), '/dyn': (200, {}, b'{}')})
        self.assertTrue(any(h.startswith('/dyn') for h in server.hits))  # recorded run did call it
        hits_before = list(server.hits)
        again = run_scan(base + '/', 'wcag_2_1_aa', replay_from=original.snapshot)
        self.assertEqual(server.hits, hits_before)  # a different timestamp -> not in the copy -> aborted, not fetched
        self.assertEqual(findings(again)[0], findings(original)[0])

    def test_redirects_are_replayed(self):
        routes = {**ROUTES, '/go': (302, {'Location': '/'}, b'')}
        base, server, original = self.record(routes, path='/go')
        stop(server)
        again = run_scan(base + '/go', 'wcag_2_1_aa', replay_from=original.snapshot)
        self.assertEqual(findings(again), findings(original))
        self.assertEqual(again.raw['url'], base + '/')

    def test_an_address_the_copy_does_not_have_fails_clearly(self):
        base, server, original = self.record()
        with self.assertRaisesMessage(ScanFailed, COPY_UNUSABLE):
            run_scan(base + '/never-visited', 'wcag_2_1_aa', replay_from=original.snapshot)

    def test_a_missing_or_broken_copy_fails_clearly(self):
        base, server, original = self.record()
        broken = original.snapshot.parent / 'broken.zip'
        broken.write_bytes(b'this is not a zip file')
        for path in [broken, original.snapshot.parent / 'does-not-exist.zip']:
            with self.subTest(path=path.name), self.assertRaisesMessage(ScanFailed, COPY_UNUSABLE):
                run_scan(base + '/', 'wcag_2_1_aa', replay_from=path)

    def test_a_replay_keeps_nothing(self):
        base, server, original = self.record()
        self.assertIsNone(run_scan(base + '/', 'wcag_2_1_aa', replay_from=original.snapshot).snapshot)

    def test_recording_and_replaying_together_is_a_mistake(self):
        with self.assertRaises(ValueError):
            run_scan('http://127.0.0.1:1/', 'wcag_2_1_aa', record_snapshot=True, replay_from=Path('x.zip'))

    def test_the_live_network_policy_cannot_be_used_during_a_replay(self):
        """Even if the copy somehow let a request through, the proxy refuses it: replays use an offline policy."""
        base, server, original = self.record()
        calls = []
        run_scan(base + '/', 'wcag_2_1_aa', replay_from=original.snapshot, policy=lambda host, port: (calls.append(host), ['127.0.0.1'])[1])
        self.assertEqual(calls, [])  # the caller's policy was replaced, and the browser never asked the proxy anything
