import socket
from unittest import mock

from django.test import SimpleTestCase, override_settings

from .urlguard import BlockedUrl, browser_ipv4, check_url


def resolves_to(*addresses):
    """Patch DNS so a name resolves to the given addresses (no real network in tests)."""
    infos = [(socket.AF_INET6 if ':' in a else socket.AF_INET, socket.SOCK_STREAM, 6, '', (a, 0)) for a in addresses]
    return mock.patch('scans.urlguard.socket.getaddrinfo', return_value=infos)


class CheckUrlTests(SimpleTestCase):
    def assertBlocked(self, url, *addresses):
        with resolves_to(*(addresses or ('127.0.0.1',))), self.assertRaises(BlockedUrl):
            check_url(url)

    def assertAllowed(self, url, *addresses):
        with resolves_to(*addresses):
            check_url(url)

    def test_blocks_non_public_addresses(self):
        for address in ['127.0.0.1', '127.1.2.3', '10.0.0.5', '172.16.0.1', '172.31.255.255', '192.168.1.1', '169.254.169.254',
                        '100.64.0.1', '0.0.0.0', '192.0.2.1', '224.0.0.1', '240.0.0.1', '::1', '::', 'fc00::1', 'fd12:3456::1',
                        'fe80::1', 'ff02::1', '::ffff:127.0.0.1', '::ffff:10.0.0.1', '::ffff:169.254.169.254']:
            with self.subTest(address=address):
                self.assertBlocked('https://site.example', address)

    def test_allows_public_addresses(self):
        for address in ['93.184.216.34', '8.8.8.8', '1.1.1.1', '2606:4700:4700::1111', '::ffff:8.8.8.8']:
            with self.subTest(address=address):
                self.assertAllowed('https://site.example', address)

    def test_one_private_answer_is_enough_to_block(self):
        self.assertBlocked('https://site.example', '93.184.216.34', '10.0.0.5')
        self.assertBlocked('https://site.example', '2606:4700:4700::1111', '::1')

    def test_cloud_metadata_names_and_literals(self):
        self.assertBlocked('http://169.254.169.254/latest/meta-data/', '169.254.169.254')
        self.assertBlocked('http://metadata.google.internal/', '169.254.169.254')
        self.assertBlocked('http://localhost:8000/admin/', '127.0.0.1', '::1')

    def test_only_http_and_https(self):
        for url in ['ftp://example.com', 'file:///etc/passwd', 'javascript:alert(1)', 'gopher://example.com', 'example.com', '', 'https://']:
            with self.subTest(url=url), resolves_to('93.184.216.34'), self.assertRaises(BlockedUrl):
                check_url(url)

    def test_no_credentials_in_the_url(self):
        with resolves_to('93.184.216.34'), self.assertRaises(BlockedUrl):
            check_url('https://user:pw@example.com')

    def test_unresolvable_host_is_not_a_guard_matter(self):
        with mock.patch('scans.urlguard.socket.getaddrinfo', side_effect=socket.gaierror('no such host')):
            check_url('https://no-such-host.example')  # the browser reports "site not found"

    def test_messages_are_user_facing(self):
        with resolves_to('127.0.0.1'), self.assertRaisesMessage(BlockedUrl, '내부망'):
            check_url('https://site.example')
        with self.assertRaisesMessage(BlockedUrl, 'http 또는 https'):
            check_url('ftp://example.com')

    def test_private_hosts_can_be_allowed_for_development(self):
        with override_settings(SCAN_ALLOW_PRIVATE_HOSTS=True), resolves_to('127.0.0.1'):
            check_url('http://localhost:8000/')
        with override_settings(SCAN_ALLOW_PRIVATE_HOSTS=True), self.assertRaises(BlockedUrl):  # scheme rules still apply
            check_url('file:///etc/passwd')

    def test_default_is_strict(self):
        with resolves_to('127.0.0.1'), self.assertRaises(BlockedUrl):
            check_url('http://localhost/')

    def test_real_resolution_of_ip_literals(self):
        # no patching: literals resolve without DNS, including the sneaky spellings
        for url in ['http://127.0.0.1/', 'http://[::1]/', 'http://0x7f.0.0.1/', 'http://2130706433/', 'http://0177.0.0.1/', 'http://10.1.2.3/']:
            with self.subTest(url=url), self.assertRaises(BlockedUrl):
                check_url(url)


class BrowserSpellingTests(SimpleTestCase):
    """Chrome reads these as plain IPv4 addresses; the guard must too, whatever the OS resolver does."""

    def no_dns(self):
        return mock.patch('scans.urlguard.socket.getaddrinfo', side_effect=socket.gaierror('not resolvable'))

    def test_decoding(self):
        expected = {
            '127.0.0.1': '127.0.0.1', '127.1': '127.0.0.1', '127.0.1': '127.0.0.1', '2130706433': '127.0.0.1',
            '0x7f000001': '127.0.0.1', '0x7f.0.0.1': '127.0.0.1', '0177.0.0.1': '127.0.0.1', '017700000001': '127.0.0.1',
            '127.0.0.1.': '127.0.0.1', '0300.0250.0.1': '192.168.0.1', '10.1': '10.0.0.1', '172.16.1': '172.16.0.1',
            '0xA9FEA9FE': '169.254.169.254', '134744072': '8.8.8.8', '0x08080808': '8.8.8.8', '0': '0.0.0.0', '0x': '0.0.0.0',
        }
        for host, address in expected.items():
            with self.subTest(host=host):
                self.assertEqual(browser_ipv4(host), address)

    def test_not_ipv4_spellings(self):
        for host in ['example.com', 'localhost', '1.2.3.4.5', '256.1.1.1', '1.2.3.256', '4294967296', '09.1.1.1', '1_0.0.0.1', 'a.1', '', '..', '١٢٧.0.0.1']:
            with self.subTest(host=host):
                self.assertIsNone(browser_ipv4(host))

    def test_every_loopback_and_private_spelling_is_blocked_without_dns(self):
        urls = ['http://2130706433/', 'http://0x7f.0.0.1/', 'http://0177.0.0.1/', 'http://127.1/', 'http://0x7f000001/', 'http://127.0.0.1./',
                'http://0300.0250.0.1/', 'http://10.1/', 'http://0xA9FEA9FE/latest/meta-data/', 'http://%31%32%37.0.0.1/', 'http://127。0。0。1/',
                'http://０x7f.0.0.1/', 'http://[::ffff:7f00:1]/', 'http://[::ffff:127.0.0.1]/', 'http://[0:0:0:0:0:0:0:1]/']
        for url in urls:
            with self.subTest(url=url), self.no_dns(), self.assertRaises(BlockedUrl):
                check_url(url)

    def test_public_spellings_still_work(self):
        for url in ['http://134744072/', 'http://0x08080808/', 'http://8.8.8.8/', 'http://8.8.2056/']:
            with self.subTest(url=url), self.no_dns():
                check_url(url)

    def test_decoded_hosts_are_not_resolved_again(self):
        with mock.patch('scans.urlguard.socket.getaddrinfo') as dns:
            check_url('http://134744072/')
            with self.assertRaises(BlockedUrl):
                check_url('http://2130706433/')
        dns.assert_not_called()


class MalformedUrlTests(SimpleTestCase):
    """Found by fuzzing: a broken [IPv6] bracket made urlsplit raise ValueError out of the guard."""

    def test_malformed_urls_are_blocked_not_crashing(self):
        urls = ['http://[90x/', 'http://[/', 'http://]/', 'http://[::1/', 'http://[::1]x/', 'http://[::1]:99999999/', 'http://[zz]/',
                'http://24%zz%[]0x/', 'http://_]1]a70x3d.8/', 'http://bf5:..0x[。.470X /', 'http://[]/', 'http://[:::]/']
        for url in urls:
            with self.subTest(url=url), mock.patch('scans.urlguard.socket.getaddrinfo', side_effect=socket.gaierror('x')):
                with self.assertRaises(BlockedUrl):
                    check_url(url)

    def test_ipv6_literal_without_dns(self):
        with mock.patch('scans.urlguard.socket.getaddrinfo', side_effect=socket.gaierror('x')):
            check_url('http://[2606:4700:4700::1111]/')  # public: fine
            for url in ['http://[::1]/', 'http://[fe80::1]/', 'http://[fd00::1]/']:
                with self.assertRaises(BlockedUrl):
                    check_url(url)
