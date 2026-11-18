from django.test import SimpleTestCase

from .urlnorm import InvalidUrl, normalize_url, page_key

# Expected values are what the frontend's normalizeUrl (shared/api/url.ts) returns for the same input
# (checked by running the frontend function in Node, 2026-11-17).
SAME_AS_FRONTEND = {
    'https://example.com/?': 'https://example.com/?',
    'https://example.com/a|b': 'https://example.com/a|b',
    'https://example.com./x': 'https://example.com./x',
    'https://example.com/ü?q=한글': 'https://example.com/%C3%BC?q=%ED%95%9C%EA%B8%80',
    'https://EXAMPLE.com/Path/To?A=B&c=d e': 'https://example.com/Path/To?A=B&c=d%20e',
    'https://example.com/a%20b': 'https://example.com/a%20b',
    'https://example.com//x': 'https://example.com//x',
    'https://bücher.de/x': 'https://xn--bcher-kva.de/x',
    'example.com': 'https://example.com',
    '  https://Example.COM/  ': 'https://example.com',
    'http://example.com/': 'http://example.com',
    'http://example.com:80/a/': 'http://example.com/a',
    'https://example.com:443': 'https://example.com',
    'https://example.com:8443/x': 'https://example.com:8443/x',
    'https://example.com#frag': 'https://example.com',
    'https://example.com/a?b=1#c': 'https://example.com/a?b=1',
    'https://example.com?b=1': 'https://example.com/?b=1',
    'https://example.com/a/b/../c': 'https://example.com/a/c',
    'https://example.com/a/./b': 'https://example.com/a/b',
    'https://example.com/a b': 'https://example.com/a%20b',
    'localhost:3000': 'https://localhost:3000',
    'http://localhost': 'http://localhost',
    'www.example.com/path/': 'https://www.example.com/path',
}


class NormalizeUrlTests(SimpleTestCase):
    def test_same_result_as_frontend(self):
        for raw, expected in SAME_AS_FRONTEND.items():
            with self.subTest(raw=raw):
                self.assertEqual(normalize_url(raw), expected)

    def test_is_idempotent(self):
        for expected in SAME_AS_FRONTEND.values():
            with self.subTest(url=expected):
                self.assertEqual(normalize_url(expected), expected)

    def test_rejects_bad_input(self):
        for raw in ['', '   ', 'ftp://example.com', 'javascript:alert(1)', 'intranet', 'https://exa mple.com', 'https://', 'https://example.com:99999', 'file:///etc/passwd']:
            with self.subTest(raw=raw), self.assertRaises(InvalidUrl):
                normalize_url(raw)

    def test_rejects_credentials(self):
        with self.assertRaises(InvalidUrl):
            normalize_url('https://user:pw@example.com')

    def test_error_messages_are_user_facing(self):
        with self.assertRaisesMessage(InvalidUrl, '도메인을 확인해 주세요'):
            normalize_url('intranet')
        with self.assertRaisesMessage(InvalidUrl, 'http 또는 https'):
            normalize_url('ftp://example.com')


class PageKeyTests(SimpleTestCase):
    def test_same_page_same_key(self):
        self.assertEqual(page_key('https://Example.com/a/'), page_key('https://example.com/a#top'))

    def test_query_is_part_of_the_page(self):
        self.assertNotEqual(page_key('https://example.com/board?id=1'), page_key('https://example.com/board?id=2'))
        self.assertEqual(page_key('https://example.com/board?id=3'), 'https://example.com/board?id=3')

    def test_root(self):
        self.assertEqual(page_key('https://example.com'), 'https://example.com/')
        self.assertEqual(page_key('https://example.com/?x=1'), 'https://example.com/?x=1')
