"""Offline tests for OpenFooty view contract drift detection."""
from __future__ import annotations

import unittest

from openfooty_contract_drift import EXPECTED_VIEWS, check_contract_drift


class _Cursor:
    def __init__(self, rows):
        self.rows = rows

    def execute(self, sql, params=None):
        return None

    def fetchall(self):
        return list(self.rows)

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


class _Connection:
    def __init__(self, rows):
        self.rows = rows

    def cursor(self):
        return _Cursor(self.rows)

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def connector(rows):
    return lambda database_url: _Connection(rows)


def expected_rows():
    return [
        (view, column, data_type)
        for view, columns in EXPECTED_VIEWS.items()
        for column, data_type in columns.items()
    ]


class ContractDriftTests(unittest.TestCase):
    def test_matching_contract_passes(self):
        result = check_contract_drift("postgresql://example", connect=connector(expected_rows()))
        self.assertEqual(result["status"], "pass")
        self.assertEqual(result["missing"], [])

    def test_missing_column_fails(self):
        rows = expected_rows()
        rows = [row for row in rows if not (row[0] == "v_prediction_results" and row[1] == "home_score")]
        result = check_contract_drift("postgresql://example", connect=connector(rows))
        self.assertEqual(result["status"], "fail")
        self.assertIn({"view": "v_prediction_results", "column": "home_score"}, result["missing"])

    def test_extra_column_warns(self):
        rows = expected_rows() + [("v_prediction_results", "new_optional_column", "text")]
        result = check_contract_drift("postgresql://example", connect=connector(rows))
        self.assertEqual(result["status"], "warn")
        self.assertEqual(result["unexpected"][0]["column"], "new_optional_column")

    def test_type_alias_is_not_a_change(self):
        rows = [
            (
                view,
                column,
                (
                    "timestamp"
                    if (view, column) == ("v_prediction_fixtures", "local_kickoff")
                    else data_type
                ),
            )
            for view, column, data_type in expected_rows()
        ]
        result = check_contract_drift("postgresql://example", connect=connector(rows))
        self.assertEqual(result["status"], "pass")

    def test_type_change_fails(self):
        rows = [
            (view, column, ("text" if (view, column) == ("v_prediction_results", "home_score") else data_type))
            for view, column, data_type in expected_rows()
        ]
        result = check_contract_drift("postgresql://example", connect=connector(rows))
        self.assertEqual(result["status"], "fail")
        self.assertEqual(result["type_changed"][0]["column"], "home_score")


if __name__ == "__main__":
    unittest.main()
