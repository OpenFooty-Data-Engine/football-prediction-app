"""Offline tests for the manual read-only App identity bridge probe."""
from __future__ import annotations

import json
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from scripts import openfooty_app_identity_bridge_probe as probe


class FakeCursor:
    def __init__(self, team_rows=None, link_rows=None, approval_rows=None):
        self.team_rows = team_rows or []
        self.link_rows = link_rows or []
        self.approval_rows = approval_rows or []
        self.statements = []
        self.params = []
        self.rows = []
        self.closed = False

    def execute(self, statement, params=None):
        self.statements.append(statement)
        self.params.append(params)
        if statement == probe.SQL_SELECT_TEAMS:
            self.rows = self.team_rows
        elif statement == probe.SQL_SELECT_LINKS:
            self.rows = self.link_rows
        elif statement == probe.SQL_SELECT_APPROVAL_AUDIT:
            self.rows = self.approval_rows
        else:
            self.rows = []

    def fetchall(self):
        return list(self.rows)

    def close(self):
        self.closed = True


class FakeConnection:
    def __init__(self, cursor):
        self.fake_cursor = cursor
        self.rolled_back = False
        self.closed = False
        self.committed = False

    def cursor(self):
        return self.fake_cursor

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True

    def commit(self):
        self.committed = True
        raise AssertionError("read-only probe must never commit")


def _team(team_id, name, provider="sportmonks"):
    return {
        "team_id": team_id,
        "name": name,
        "short_name": name,
        "country": "England",
        "source_provider": provider,
        "provider_updated_at": None,
        "collected_at": None,
        "raw_payload": {"must_not_be_returned": True},
    }


class OpenFootyAppIdentityBridgeProbeTests(unittest.TestCase):
    def test_missing_database_url_fails_before_connecting(self):
        called = []
        with self.assertRaisesRegex(ValueError, "PROVIDER_DATABASE_URL is required"):
            probe.run_probe("", connect=lambda url: called.append(url))
        self.assertEqual(called, [])

    def test_read_only_transaction_precedes_selects_and_rolls_back(self):
        cursor = FakeCursor(team_rows=[_team("app-everton-1", "Everton FC")])
        connection = FakeConnection(cursor)
        report = probe.run_probe(
            "postgresql://redacted-example",
            connect=lambda url: connection,
            retrieved_at_utc=datetime(2026, 12, 6, tzinfo=timezone.utc),
        )

        self.assertEqual(cursor.statements[0], "SET TRANSACTION READ ONLY")
        self.assertEqual(cursor.statements[1], "SET statement_timeout = '10s'")
        self.assertEqual(cursor.statements[2], probe.SQL_SELECT_TEAMS)
        self.assertTrue(all(s.startswith("SELECT ") for s in cursor.statements[2:]))
        self.assertTrue(connection.rolled_back)
        self.assertTrue(connection.closed)
        self.assertTrue(cursor.closed)
        self.assertFalse(connection.committed)
        self.assertTrue(report["read_only_transaction"])
        self.assertFalse(report["writes_performed"])
        self.assertEqual(report["bridge_mappings_created"], 0)

    def test_query_is_limited_to_four_target_clubs_and_safe_columns(self):
        cursor = FakeCursor()
        connection = FakeConnection(cursor)
        probe.run_probe("postgresql://redacted-example", connect=lambda url: connection)

        team_sql = cursor.statements[2]
        self.assertIn("FROM football_teams", team_sql)
        self.assertIn("lower(btrim(name)) = ANY(%s)", team_sql)
        self.assertIn("lower(btrim(short_name)) = ANY(%s)", team_sql)
        self.assertNotIn("raw_payload", team_sql)
        self.assertEqual(cursor.params[2], (list(probe.ALL_ALIASES), list(probe.ALL_ALIASES)))
        for statement in cursor.statements[2:]:
            self.assertRegex(statement.lstrip(), r"^SELECT\\s")
            self.assertNotRegex(
                statement,
                r"\\b(INSERT|UPDATE|DELETE|CREATE|ALTER|DROP|TRUNCATE|UPSERT)\\b",
            )

    def test_multiple_app_team_ids_are_reported_as_ambiguous(self):
        cursor = FakeCursor(
            team_rows=[
                _team("everton-provider-a", "Everton"),
                _team("everton-provider-b", "Everton FC", provider="api_football"),
            ]
        )
        connection = FakeConnection(cursor)
        report = probe.run_probe("postgresql://redacted-example", connect=lambda url: connection)
        everton = next(row for row in report["teams"] if row["team"] == "everton")
        self.assertEqual(everton["app_team_id_status"], "ambiguous_multiple_app_team_ids")
        self.assertEqual(everton["app_team_id_candidate_count"], 2)
        self.assertFalse(everton["openfooty_app_bridge_mapping_approved"])

    def test_provider_link_and_audit_rows_do_not_auto_approve_bridge(self):
        cursor = FakeCursor(
            team_rows=[_team("app-millwall-1", "Millwall FC")],
            link_rows=[
                {
                    "link_id": "link-1",
                    "provider": "openfootball",
                    "entity_type": "team",
                    "provider_entity_id": "openfootball:team:67f7ab89a959c41c3f4d",
                    "canonical_entity_id": "app-millwall-1",
                    "first_seen_at": None,
                    "last_seen_at": None,
                }
            ],
            approval_rows=[
                {
                    "link_id": "link-1",
                    "provider": "openfootball",
                    "entity_type": "team",
                    "provider_entity_id": "openfootball:team:67f7ab89a959c41c3f4d",
                    "canonical_entity_id": "app-millwall-1",
                    "approval_reason": "historical provider link audit",
                    "recorded_at": None,
                }
            ],
        )
        connection = FakeConnection(cursor)
        report = probe.run_probe("postgresql://redacted-example", connect=lambda url: connection)
        millwall = next(row for row in report["teams"] if row["team"] == "millwall")
        self.assertEqual(millwall["app_team_id_status"], "single_candidate")
        self.assertEqual(len(millwall["provider_link_evidence"]), 1)
        self.assertEqual(len(millwall["provider_link_approval_audit_evidence"]), 1)
        self.assertFalse(millwall["openfooty_app_bridge_mapping_approved"])

    def test_missing_team_rows_are_not_reported_as_successful_mappings(self):
        cursor = FakeCursor()
        connection = FakeConnection(cursor)
        report = probe.run_probe("postgresql://redacted-example", connect=lambda url: connection)
        self.assertTrue(all(row["app_team_id_status"] == "not_found" for row in report["teams"]))
        self.assertEqual(len(cursor.statements), 3)

    def test_report_excludes_raw_payload_and_connection_string(self):
        cursor = FakeCursor(team_rows=[_team("app-fulham-1", "Fulham FC")])
        connection = FakeConnection(cursor)
        report = probe.run_probe(
            "postgresql://private-user:private-password@private-host/db",
            connect=lambda url: connection,
        )
        rendered = json.dumps(report, sort_keys=True)
        self.assertNotIn("raw_payload", rendered)
        self.assertNotIn("private-password", rendered)
        self.assertNotIn("private-host", rendered)

    def test_error_reporting_suppresses_connection_exception_text(self):
        with patch.object(
            probe,
            "run_probe",
            side_effect=RuntimeError("postgresql://private-user:private-password@private-host/db"),
        ):
            with patch.dict("os.environ", {"PROVIDER_DATABASE_URL": "postgresql://secret"}):
                with patch("sys.argv", ["probe", "--output", "/tmp/identity-probe-test.json"]):
                    from io import StringIO
                    import contextlib

                    stdout = StringIO()
                    with contextlib.redirect_stdout(stdout):
                        result = probe.main()
        self.assertEqual(result, 1)
        self.assertNotIn("private-password", stdout.getvalue())
        self.assertNotIn("private-host", stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
