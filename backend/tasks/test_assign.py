from datetime import datetime, timedelta

from django.test import SimpleTestCase

from .assign import choose_assignee, priority_for

T0 = datetime(2026, 11, 1)


class ChooseAssigneeTests(SimpleTestCase):
    def test_nobody_with_the_role(self):
        self.assertIsNone(choose_assignee([], {}))

    def test_fewest_open_tasks_wins(self):
        candidates = [(1, T0), (2, T0 + timedelta(days=1))]
        self.assertEqual(choose_assignee(candidates, {1: 3, 2: 1}), 2)

    def test_tie_goes_to_the_earliest_joined(self):
        candidates = [(1, T0 + timedelta(days=2)), (2, T0)]
        self.assertEqual(choose_assignee(candidates, {1: 1, 2: 1}), 2)

    def test_missing_count_means_zero(self):
        self.assertEqual(choose_assignee([(1, T0), (2, T0 + timedelta(days=1))], {1: 1}), 2)

    def test_same_joined_at_falls_back_to_the_smaller_id(self):
        self.assertEqual(choose_assignee([(9, T0), (4, T0)], {}), 4)


class PriorityTests(SimpleTestCase):
    def test_severity_to_priority(self):
        self.assertEqual([priority_for(s) for s in ('critical', 'serious', 'moderate', 'minor', 'x')],
                         ['high', 'high', 'normal', 'low', 'normal'])
