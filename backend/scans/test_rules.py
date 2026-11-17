from django.test import SimpleTestCase

from .rules import CATEGORIES, KO, axe_tags, category_of, severity_of, texts_for, wcag_criterion_of

ROLE_RULES_SEED = {'color_contrast', 'alt_text', 'keyboard', 'form_label', 'other'}  # docs/db/schema.sql


class CategoryTests(SimpleTestCase):
    def test_categories_are_exactly_the_role_rules_keys(self):
        self.assertEqual(set(CATEGORIES), ROLE_RULES_SEED)

    def test_rule_to_category(self):
        expected = {
            'color_contrast': ['color-contrast', 'color-contrast-enhanced', 'link-in-text-block'],
            'alt_text': ['image-alt', 'input-image-alt', 'svg-img-alt', 'role-img-alt', 'area-alt', 'object-alt', 'button-name', 'frame-title'],
            'form_label': ['label', 'label-title-only', 'select-name', 'aria-input-field-name', 'autocomplete-valid', 'form-field-multiple-labels'],
            'keyboard': ['aria-hidden-focus', 'focus-order-semantics', 'tabindex', 'scrollable-region-focusable', 'nested-interactive', 'accesskeys', 'target-size'],
            'other': ['link-name', 'identical-links-same-purpose', 'html-has-lang', 'document-title', 'region', 'list', 'meta-viewport', 'something-new'],
        }
        for category, rules in expected.items():
            for rule in rules:
                with self.subTest(rule=rule):
                    self.assertEqual(category_of(rule), category)

    def test_every_korean_rule_maps_to_a_known_category(self):
        for rule in KO:
            self.assertIn(category_of(rule), CATEGORIES)


class SeverityAndWcagTests(SimpleTestCase):
    def test_severity(self):
        for impact in ('critical', 'serious', 'moderate', 'minor'):
            self.assertEqual(severity_of(impact), impact)
        self.assertEqual(severity_of(None), 'moderate')
        self.assertEqual(severity_of('weird'), 'moderate')

    def test_wcag_criterion(self):
        self.assertEqual(wcag_criterion_of(['cat.color', 'wcag2aa', 'wcag143']), '1.4.3')
        self.assertEqual(wcag_criterion_of(['wcag1410']), '1.4.10')
        self.assertEqual(wcag_criterion_of(['wcag2111']), '2.1.11')
        self.assertEqual(wcag_criterion_of(['wcag412', 'wcag244']), '4.1.2')  # first criterion tag wins
        self.assertIsNone(wcag_criterion_of(['wcag2a', 'wcag21aa', 'wcag22aa', 'best-practice']))
        self.assertIsNone(wcag_criterion_of([]))


class StandardTagTests(SimpleTestCase):
    def test_tags_are_cumulative(self):
        self.assertEqual(axe_tags('wcag_2_0_a'), ['wcag2a'])
        self.assertEqual(axe_tags('wcag_2_1_a'), ['wcag2a', 'wcag21a'])
        self.assertEqual(axe_tags('wcag_2_1_aa'), ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
        # the frontend's live run uses exactly these five tags for "WCAG 2.2 AA"
        self.assertEqual(axe_tags('wcag_2_2_aa'), ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'])

    def test_unknown_standard_is_rejected(self):
        with self.assertRaises(ValueError):
            axe_tags('kwcag_2_2')

    def test_returned_list_is_a_copy(self):
        axe_tags('wcag_2_0_a').append('x')
        self.assertEqual(axe_tags('wcag_2_0_a'), ['wcag2a'])


class TextTests(SimpleTestCase):
    def test_korean_copy_for_known_rule(self):
        self.assertEqual(texts_for('image-alt', 'en help', 'en desc'), ('이미지에 설명이 없어요', '화면낭독기 사용자는 이미지 내용을 알 수 없어요'))

    def test_falls_back_to_axe_text(self):
        self.assertEqual(texts_for('region', 'All page content...', 'Ensure all...'), ('All page content...', 'Ensure all...'))

    def test_table_has_the_31_frontend_rules(self):
        # frontend live.ts KO has 31 rules; keys and texts were compared 1:1 on 2026-11-17
        self.assertEqual(len(KO), 31)
