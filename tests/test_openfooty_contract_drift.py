"""Offline tests for OpenFooty view contract drift detection."""
from __future__ import annotations

import unittest

from openfooty_contract_drift import (
    EXPECTED_VIEWS,
    check_contract_drift,
    fetch_view_columns,
)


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
    def __init__(self, rows, statements=None):
        self.rows = rows
        self.statements = statements if statements is not None else []

    def execute(self, statement, params=None):
        self.statements.append(statement)
        return self

    def cursor(self):
        return _Cursor(self.rows)

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def connector(rows, statements=None):
    return lambda database_url: _Connection(rows, statements)


def expected_rows():
    return [
        (view, column, data_type)
        for view, columns in EXPECTED_VIEWS.items()
        for column, data_type in columns.items()
    ]


class ContractDriftTimeoutTests(unittest.TestCase):
    def test_the_drift_query_is_bounded_by_a_statement_timeout(self):
        statements: list[str] = []

        fetch_view_columns(
            "postgresql://example", connect=connector(expected_rows(), statements)
        )

        self.assertTrue(
            any("statement_timeout" in statement for statement in statements),
            msg=f"no statement timeout issued: {statements}",
        )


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
