import json
from pathlib import Path

from django.test import SimpleTestCase

from .fingerprint import fingerprint
from .parse import HTML_SNIPPET_MAX, MAX_NODES_PER_ISSUE, SELECTOR_MAX, parse_axe, selector_of

RAW = json.loads((Path(__file__).parent / 'testdata' / 'axe_raw_sample.json').read_text(encoding='utf-8'))
URL = RAW['url']


def violation(rule='image-alt', impact='serious', nodes=1, **kw):
    return {'id': rule, 'impact': impact, 'help': 'h', 'description': 'd', 'tags': [], 'nodeCount': nodes,
            'nodes': [{'target': [f'#n{i}'], 'html': '<i>', 'failureSummary': '', 'rect': None} for i in range(nodes)], **kw}


class ParseSampleTests(SimpleTestCase):
    def setUp(self):
        self.issues = parse_axe(RAW, URL, page_height=2400)
        self.by_rule = {i.rule_id: i for i in self.issues}

    def test_one_issue_per_violation_numbered_by_severity(self):
        self.assertEqual([i.rule_id for i in self.issues], ['image-alt', 'label', 'color-contrast', 'html-has-lang', 'link-name', 'target-size', 'region'])
        self.assertEqual([i.issue_no for i in self.issues], list(range(1, 8)))
        self.assertEqual([i.severity for i in self.issues], ['critical', 'critical', 'serious', 'serious', 'serious', 'serious', 'moderate'])

    def test_columns(self):
        contrast = self.by_rule['color-contrast']
        self.assertEqual((contrast.category, contrast.wcag_criterion), ('color_contrast', '1.4.3'))
        self.assertEqual(contrast.title, '글자와 배경의 색 대비가 부족해요')
        self.assertEqual(self.by_rule['target-size'].category, 'keyboard')
        region = self.by_rule['region']  # no Korean copy, no impact, no criterion
        self.assertEqual((region.category, region.severity, region.wcag_criterion), ('other', 'moderate', None))
        self.assertEqual(region.title, 'All page content should be contained by landmarks')

    def test_pin_numbers_run_over_the_whole_scan(self):
        pins = [e.pin_no for i in self.issues for e in i.elements]
        self.assertEqual(pins, list(range(1, 13)))

    def test_bbox_is_rounded_page_pixels(self):
        hero = self.by_rule['image-alt'].elements[0]
        self.assertEqual((hero.css_selector, hero.bbox), ('img.hero', (408, 75, 272, 218)))

    def test_bbox_is_none_without_rect_or_outside_the_capture(self):
        self.assertIsNone(self.by_rule['link-name'].elements[0].bbox)  # hidden: no rect
        self.assertIsNone(self.by_rule['target-size'].elements[1].bbox)  # x >= viewport width
        self.assertIsNone(self.by_rule['region'].elements[1].bbox)  # y >= page height
        self.assertIsNotNone(self.by_rule['color-contrast'].elements[2].bbox)  # y=2300 < 2400

    def test_page_height_unknown_keeps_tall_elements(self):
        issues = {i.rule_id: i for i in parse_axe(RAW, URL)}
        self.assertIsNotNone(issues['region'].elements[1].bbox)

    def test_fingerprint_is_per_rule_and_page(self):
        fps = [i.fingerprint for i in self.issues]
        self.assertEqual(len(set(fps)), 7)
        self.assertTrue(all(len(f) == 64 for f in fps))
        self.assertEqual(self.by_rule['label'].fingerprint, fingerprint('label', URL))
        other_page = {i.rule_id: i for i in parse_axe(RAW, 'https://example.com/about')}
        self.assertNotEqual(other_page['label'].fingerprint, self.by_rule['label'].fingerprint)


class ParseLimitTests(SimpleTestCase):
    def test_node_cap(self):
        raw = {'violations': [violation(nodes=MAX_NODES_PER_ISSUE + 30)]}
        (issue,) = parse_axe(raw, URL)
        self.assertEqual(len(issue.elements), MAX_NODES_PER_ISSUE)

    def test_long_values_are_cut_to_column_sizes(self):
        v = violation(nodes=1, id='x' * 150, help='t' * 300)
        v['nodes'][0].update(target=['a' * 400, ['b' * 400]], html='h' * 1000)
        (issue,) = parse_axe({'violations': [v]}, URL)
        self.assertEqual((len(issue.rule_id), len(issue.title)), (100, 255))
        self.assertEqual(len(issue.elements[0].css_selector), SELECTOR_MAX)
        self.assertEqual(len(issue.elements[0].html_snippet), HTML_SNIPPET_MAX)

    def test_no_violations(self):
        self.assertEqual(parse_axe({'violations': []}, URL), [])

    def test_selector_of(self):
        self.assertEqual(selector_of(['#app', ['iframe', 'a.x']]), '#app iframe a.x')
        self.assertEqual(selector_of(['button.cta']), 'button.cta')
        self.assertEqual(selector_of([]), '')

    def test_same_severity_keeps_axe_order(self):
        raw = {'violations': [violation('b-rule', 'minor'), violation('a-rule', 'minor'), violation('c-rule', 'critical')]}
        self.assertEqual([i.rule_id for i in parse_axe(raw, URL)], ['c-rule', 'b-rule', 'a-rule'])


class FingerprintTests(SimpleTestCase):
    def test_same_rule_same_page(self):
        self.assertEqual(fingerprint('label', 'https://Example.com/a/'), fingerprint('label', 'https://example.com/a#top'))

    def test_differs_by_rule_page_and_query(self):
        base = fingerprint('label', 'https://example.com/a')
        self.assertNotEqual(base, fingerprint('image-alt', 'https://example.com/a'))
        self.assertNotEqual(base, fingerprint('label', 'https://example.com/b'))
        self.assertNotEqual(fingerprint('label', 'https://example.com/a?id=1'), fingerprint('label', 'https://example.com/a?id=2'))
