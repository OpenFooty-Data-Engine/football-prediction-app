"""Offline tests for the read-only Neon prediction-view consumer."""
from __future__ import annotations

import unittest
from types import SimpleNamespace

import psycopg

import openfooty_neon_reader as reader


class FakeCursor:
    def __init__(self, responses, statements):
        self.responses = list(responses)
        self.statements = statements
        self.current = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def execute(self, statement, params):
        self.statements.append((statement, params))
        self.current = self.responses.pop(0) if self.responses else []

    def fetchall(self):
        return self.current


class FakeConnection:
    def __init__(self, responses):
        self.responses = responses
        self.statements = []
        self.closed = False

    def cursor(self, *, row_factory=None):
        return FakeCursor(self.responses, self.statements)

    def execute(self, statement, params=None):
        self.statements.append((statement, params))
        return self

    def close(self):
        self.closed = True


class NeonReaderTests(unittest.TestCase):
    def test_catalogue_reads_only_prediction_views_and_closes_connection(self):
        connection = FakeConnection([[{"fixture_id": "fixture-1"}]])
        used = []

        def connect(url):
            used.append(url)
            return connection

        rows = reader.load_fixture_catalogue(
            "postgresql://read-only@example.test/db", connect=connect
        )

        self.assertEqual(rows, [{"fixture_id": "fixture-1"}])
        self.assertEqual(used, ["postgresql://read-only@example.test/db"])
        self.assertTrue(connection.closed)
        self.assertEqual(connection.statements[0][0], "SET LOCAL statement_timeout = '10s'")
        sql = connection.statements[1][0]
        self.assertIn("openfooty.v_prediction_fixtures", sql)
        self.assertIn("openfooty.v_prediction_data_readiness", sql)
        self.assertNotIn("openfooty.fixtures ", sql)
        self.assertEqual(connection.statements[1][1], (1000,))

    def test_catalogue_scopes_to_the_latest_season_per_competition(self):
        connection = FakeConnection([[]])
        reader.load_fixture_catalogue(
            "postgresql://read-only@example.test/db", connect=lambda _: connection
        )
        sql = connection.statements[1][0]

        self.assertIn("DENSE_RANK() OVER", sql)
        self.assertIn("PARTITION BY f.competition_id", sql)
        self.assertIn("ORDER BY f.season_key DESC NULLS LAST", sql)
        self.assertIn("SELECT * FROM scoped_fixtures WHERE season_rank = 1", sql)

    def test_catalogue_bounds_both_kickoff_cohorts(self):
        """A single ascending slice of 1000 rows starved the Upcoming filter.

        The oldest fixtures of the season filled the whole cap, so the newest
        ones never reached the page and "Upcoming" was empty on real data.
        """
        connection = FakeConnection([[]])
        reader.load_fixture_catalogue(
            "postgresql://read-only@example.test/db", connect=lambda _: connection
        )
        sql = connection.statements[1][0]

        self.assertIn("bounded_cohorts", sql)
        self.assertIn(
            "PARTITION BY (l.kickoff_utc IS NOT NULL AND l.kickoff_utc >= now())", sql
        )
        self.assertNotIn("LIMIT %s", sql)
        self.assertEqual(connection.statements[1][1], (1000,))

    def test_catalogue_tolerates_pre_008_readiness_columns(self):
        connection = FakeConnection([[]])
        reader.load_fixture_catalogue(
            "postgresql://read-only@example.test/db", connect=lambda _: connection
        )
        sql = connection.statements[1][0]
        self.assertIn("to_jsonb(r)->>'home_last10_result_matches'", sql)
        self.assertNotIn("r.home_last10_result_matches", sql)

    def test_sql_literals_escape_percent_signs(self):
        sql = reader._FIXTURE_CATALOGUE_SQL
        self.assertIn("test-%%", sql)
        self.assertIn("test %%", sql)
        unescaped = []
        index = 0
        while index < len(sql):
            if sql[index] == "%":
                following = sql[index + 1] if index + 1 < len(sql) else ""
                if following == "%":
                    index += 2
                    continue
                if following not in "sbt":
                    unescaped.append(sql[index : index + 2])
            index += 1
        self.assertEqual(unescaped, [])

    def test_catalogue_limit_is_bounded(self):
        connection = FakeConnection([[]])
        reader.load_fixture_catalogue("postgresql://reader", limit=50000, connect=lambda _: connection)
        self.assertEqual(connection.statements[1][1], (1000,))

    def test_fixture_detail_reads_only_allowlisted_views(self):
        fixture = {
            "fixture_id": "fixture-1",
            "home_team_id": "home-1",
            "away_team_id": "away-1",
        }
        connection = FakeConnection([
            [fixture],
            [{"home_score": 1, "away_score": 0}],
            [{"metric_key": "shots"}],
            [{"metric_key": "goals"}],
            [{"player_name": "Player"}],
            [{"profile_version": "profile-v1"}],
            [{"dimension_key": "attacking-style"}],
        ])

        def connect(_):
            return connection

        result = reader.load_fixture_evidence(
            "postgresql://reader", "fixture-1", connect=connect
        )

        self.assertEqual(result["fixture"]["fixture_id"], "fixture-1")
        self.assertEqual(len(result["results"]), 1)
        self.assertEqual(len(result["team_statistics"]), 1)
        self.assertEqual(len(result["player_statistics"]), 1)
        self.assertEqual(len(result["availability"]), 1)
        self.assertEqual(len(result["tactical_profiles"]), 1)
        self.assertEqual(len(result["tactical_assessments"]), 1)
        self.assertTrue(connection.closed)
        self.assertEqual(len(connection.statements), 8)

    def test_results_by_fixture_ids_query_only_the_result_view(self):
        connection = FakeConnection([[{"fixture_id": "fixture-1", "home_score": 2}]])
        rows = reader.load_openfooty_results(
            "postgresql://reader",
            ["fixture-1", "fixture-2"],
            connect=lambda _: connection,
        )

        self.assertEqual(rows[0]["home_score"], 2)
        sql, params = connection.statements[1]
        self.assertIn("openfooty.v_prediction_results", sql)
        self.assertEqual(params, (["fixture-1", "fixture-2"],))
        self.assertTrue(connection.closed)

    def test_fixtures_by_ids_query_only_the_fixture_view(self):
        connection = FakeConnection([[{"fixture_id": "fixture-1"}]])
        rows = reader.load_openfooty_fixtures(
            "postgresql://reader", ["fixture-1"], connect=lambda _: connection
        )

        self.assertEqual(rows, [{"fixture_id": "fixture-1"}])
        sql, params = connection.statements[1]
        self.assertIn("openfooty.v_prediction_fixtures", sql)
        self.assertEqual(params, (["fixture-1"],))

    def test_empty_fixture_ids_do_not_connect(self):
        def connect(_):
            self.fail("must not connect")

        self.assertEqual(reader.load_openfooty_results("postgresql://reader", [], connect=connect), [])
        self.assertEqual(reader.load_openfooty_fixtures("postgresql://reader", [], connect=connect), [])

    def test_missing_database_url_fails_without_connecting(self):
        with self.assertRaisesRegex(reader.OpenFootyNeonReadError, "not configured"):
            reader.load_fixture_catalogue("", connect=lambda _: self.fail("must not connect"))

    def test_query_errors_include_sqlstate_without_raw_message(self):
        class QueryFailure(psycopg.Error):
            sqlstate = "42501"

        connection = FakeConnection([[]])
        def fail_execute(self, statement, params):
            raise QueryFailure("sensitive server detail")
        connection.cursor = lambda *, row_factory=None: type("CursorContext", (), {
            "__enter__": lambda self: type("Cursor", (), {
                "execute": fail_execute,
                "fetchall": lambda self: [],
            })(),
            "__exit__": lambda self, *args: False,
        })()
        with self.assertRaises(reader.OpenFootyNeonReadError) as caught:
            reader.load_fixture_catalogue(
                "postgresql://reader@example.test/db", connect=lambda _: connection
            )
        self.assertEqual(caught.exception.diagnostics["sqlstate"], "42501")
        self.assertEqual(caught.exception.diagnostics["stage"], "query execution")
        self.assertNotIn("sensitive server detail", str(caught.exception))

    def test_schema_drift_reports_actionable_cause(self):
        class UndefinedColumn(psycopg.Error):
            sqlstate = "42703"
            diag = SimpleNamespace(
                schema_name="openfooty",
                table_name="v_prediction_data_readiness",
                column_name="home_last10_result_matches",
            )

        connection = FakeConnection([[]])
        def fail_execute(self, statement, params):
            raise UndefinedColumn("column does not exist")
        connection.cursor = lambda *, row_factory=None: type("CursorContext", (), {
            "__enter__": lambda self: type("Cursor", (), {
                "execute": fail_execute,
                "fetchall": lambda self: [],
            })(),
            "__exit__": lambda self, *args: False,
        })()
        with self.assertRaises(reader.OpenFootyNeonReadError) as caught:
            reader.load_fixture_catalogue(
                "postgresql://reader@example.test/db", connect=lambda _: connection
            )
        diagnostics = caught.exception.diagnostics
        self.assertEqual(diagnostics["cause"], "schema_drift")
        self.assertEqual(diagnostics["column_name"], "home_last10_result_matches")
        self.assertIn("migrations", diagnostics["action"])

    def test_database_errors_are_redacted(self):
        def connect(_):
            raise psycopg.OperationalError("password=do-not-leak")

        with self.assertRaises(reader.OpenFootyNeonReadError) as caught:
            reader.load_fixture_catalogue("postgresql://reader@example.test/db", connect=connect)

        self.assertNotIn("do-not-leak", str(caught.exception))
        self.assertEqual(caught.exception.diagnostics["stage"], "connection")
        self.assertEqual(caught.exception.diagnostics["exception_type"], "OperationalError")
        self.assertEqual(caught.exception.diagnostics["host"], "example.test")
        self.assertEqual(caught.exception.diagnostics["role"], "reader")
        self.assertEqual(caught.exception.diagnostics["database"], "db")
        self.assertNotIn("do-not-leak", str(caught.exception.diagnostics))


if __name__ == "__main__":
    unittest.main()
