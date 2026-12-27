"""Card pagination must reach every fixture without the table."""
from __future__ import annotations

import unittest

import ui_pagination as pagination


class PaginationTests(unittest.TestCase):
    def test_no_rows_need_no_pages(self):
        self.assertEqual(pagination.page_count(0), 0)
        self.assertEqual(pagination.page_rows([], 0), [])
        self.assertEqual(pagination.position_label(0, 0), "0 fixtures")

    def test_pages_are_cumulative(self):
        rows = list(range(30))
        self.assertEqual(pagination.page_rows(rows, 0, 12), rows[:12])
        self.assertEqual(pagination.page_rows(rows, 1, 12), rows[:24])
        self.assertEqual(pagination.page_rows(rows, 2, 12), rows)
        self.assertEqual(pagination.remaining(1, 30, 12), 6)
        self.assertIsNone(pagination.next_page(2, 30, 12))

    def test_the_last_page_can_be_partial(self):
        self.assertEqual(pagination.page_count(25, 12), 3)
        self.assertEqual(pagination.visible_count(2, 25, 12), 25)

    def test_labels_say_what_is_shown(self):
        self.assertEqual(pagination.position_label(0, 30), "12 of 30 fixtures shown")
        self.assertEqual(pagination.position_label(2, 30), "All 30 fixtures shown")

    def test_a_page_beyond_the_end_shows_everything(self):
        self.assertEqual(pagination.page_rows([1, 2, 3], 9, 2), [1, 2, 3])

    def test_a_zero_page_size_is_a_programming_error(self):
        with self.assertRaises(ValueError):
            pagination.page_count(1, 0)
