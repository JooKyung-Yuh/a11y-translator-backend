from django.test import SimpleTestCase

from .mentions import find_mentions

PEOPLE = {1: '민준', 2: '민준호', 3: '서연', 4: 'Kim Ana', 5: '서연'}


class FindMentionsTests(SimpleTestCase):
    def test_plain_and_with_particle(self):
        self.assertEqual(find_mentions('@민준 확인 부탁해요', PEOPLE), {1})
        self.assertEqual(find_mentions('@민준님 확인', PEOPLE), {1})

    def test_longest_name_wins(self):
        self.assertEqual(find_mentions('@민준호 이거 봐 주세요', PEOPLE), {2})

    def test_several_mentions_and_names_with_spaces(self):
        self.assertEqual(find_mentions('@민준, @Kim Ana 둘 다', PEOPLE), {1, 4})

    def test_same_name_mentions_both(self):
        self.assertEqual(find_mentions('@서연 봐 주세요', PEOPLE), {3, 5})

    def test_email_and_unknown_names_are_not_mentions(self):
        self.assertEqual(find_mentions('mail me: a@민준.com', PEOPLE), set())
        self.assertEqual(find_mentions('@지수 누구죠', PEOPLE), set())
        self.assertEqual(find_mentions('no mention', PEOPLE), set())

    def test_mention_at_line_start_or_after_punctuation(self):
        self.assertEqual(find_mentions('(@민준)\n@서연', PEOPLE), {1, 3, 5})
