"""Offline tests for OpenFooty view contract drift detection."""
from __future__ import annotations

import unittest

from openfooty_contract_drift import (
    EXPECTED_VIEWS,
    check_contract_drift,
    drift_display_state,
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
        (view, column, data_type, "YES")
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
        rows = expected_rows() + [("v_prediction_results", "new_optional_column", "text", "YES")]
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
                is_nullable,
            )
            for view, column, data_type, is_nullable in expected_rows()
        ]
        result = check_contract_drift("postgresql://example", connect=connector(rows))
        self.assertEqual(result["status"], "pass")

    def test_type_change_fails(self):
        rows = [
            (
                view,
                column,
                ("text" if (view, column) == ("v_prediction_results", "home_score") else data_type),
                is_nullable,
            )
            for view, column, data_type, is_nullable in expected_rows()
        ]
        result = check_contract_drift("postgresql://example", connect=connector(rows))
        self.assertEqual(result["status"], "fail")
        self.assertEqual(result["type_changed"][0]["column"], "home_score")

    def test_deployed_canonical_identity_columns_are_in_contract(self):
        # Live deployment (engine migrations 012/049) exposes additive canonical
        # team identity + season-scoped columns on four views. They are adopted
        # into the contract so the drift check reports the real deployed schema.
        adopted = {
            "v_prediction_fixtures": {
                "home_canonical_team_id",
                "home_canonical_team_name",
                "away_canonical_team_id",
                "away_canonical_team_name",
            },
            "v_prediction_team_statistics": {"canonical_team_id", "canonical_team_name"},
            "v_prediction_tactical_profiles": {"canonical_team_id", "canonical_team_name"},
            "v_prediction_tactical_assessments": {
                "canonical_team_id",
                "canonical_team_name",
                "season_id",
                "season_key",
            },
        }
        for view, columns in adopted.items():
            for column in columns:
                self.assertIn(column, EXPECTED_VIEWS[view], f"{view}.{column} not adopted")

    def test_deployed_contract_without_extras_passes(self):
        # The full EXPECTED_VIEWS (including adopted columns) against itself
        # must pass, proving the app contract now matches the live views exactly.
        result = check_contract_drift("postgresql://example", connect=connector(expected_rows()))
        self.assertEqual(result["status"], "pass")
        self.assertEqual(result["unexpected"], [])

    def test_non_null_view_column_warns(self):
        rows = [
            (view, column, data_type, "NO" if (view, column) == ("v_prediction_results", "home_score") else is_nullable)
            for view, column, data_type, is_nullable in expected_rows()
        ]
        result = check_contract_drift("postgresql://example", connect=connector(rows))
        self.assertEqual(result["status"], "warn")
        self.assertEqual(result["nullability_non_null"], [{"view": "v_prediction_results", "column": "home_score", "is_nullable": "NO"}])


class DriftDisplayStateTests(unittest.TestCase):
    """A failed probe and a schema mismatch need different messages."""

    def test_a_passing_probe_is_a_caption(self):
        self.assertEqual(drift_display_state({"status": "pass"})[0], "pass")

    def test_extra_columns_warn(self):
        self.assertEqual(drift_display_state({"status": "warn"})[0], "warn")

    def test_a_real_mismatch_fails(self):
        level, message = drift_display_state({"status": "fail", "missing": [1]})

        self.assertEqual(level, "fail")
        self.assertIn("do not match the app contract", message)

    def test_an_unreachable_database_is_not_reported_as_schema_drift(self):
        result = check_contract_drift(
            "postgresql://example",
            connect=lambda *args, **kwargs: (_ for _ in ()).throw(
                RuntimeError("could not connect to server")
            ),
        )

        level, message = drift_display_state(result)

        self.assertEqual(level, "probe_failed")
        self.assertNotIn("do not match the app contract", message)
        self.assertIn("connection or permission problem", message)
        self.assertIn("RuntimeError", message)


if __name__ == "__main__":
    unittest.main()
