from datetime import datetime, timezone

from layer2_real_history_parity_audit import _date, _id, _timestamp_evidence


def test_source_namespaces_are_not_stripped_from_identifiers():
    assert _id("provider-a:123") == "provider-a:123"
    assert _id("provider-b:123") == "provider-b:123"
    assert _id("provider-a:123") != _id("provider-b:123")


def test_naive_timestamp_is_not_assumed_to_be_utc():
    assert _date("2026-12-02T10:00:00") is None


def test_aware_timestamp_is_normalized_to_utc():
    assert _date("2026-12-02T12:00:00+02:00") == "2026-12-02T10:00:00+00:00"


def test_timestamp_evidence_preserves_raw_value_and_unverified_status():
    evidence = _timestamp_evidence("2026-12-02T10:00:00")
    assert evidence == {
        "raw": "2026-12-02T10:00:00",
        "timezone_status": "timezone_unverified_or_invalid",
        "normalized_utc": None,
    }


def test_missing_timestamp_is_distinguished_from_naive_timestamp():
    assert _timestamp_evidence(None)["timezone_status"] == "missing"


def test_boolean_flags_are_not_compared_as_numeric_statistics():
    from layer2_real_history_parity_audit import _same_number

    assert _same_number(True, 1) is False
    assert _same_number(False, 0) is False
    assert _same_number(True, True) is False
    assert _same_number(1, "1.0") is True


def test_non_numeric_or_non_finite_values_are_not_counted_as_matching():
    from layer2_real_history_parity_audit import _same_number

    assert _same_number("unknown", "unknown") is False
    assert _same_number(float("nan"), float("nan")) is False
    assert _same_number(float("inf"), float("inf")) is False
    assert _same_number("12", 12) is True


def test_totals_aggregate_across_all_successful_seasons():
    from layer2_real_history_parity_audit import _empty_totals, _sum_totals

    totals = _empty_totals()
    totals["teams_compared"] = 2
    first = {"totals": totals}
    second_totals = _empty_totals()
    second_totals["teams_compared"] = 3
    assert _sum_totals([first, {"totals": second_totals}])["teams_compared"] == 5


def test_main_attempts_every_season_and_marks_report_incomplete(
    monkeypatch, tmp_path
):
    import json
    import layer2_real_history_parity_audit as audit

    seasons = [
        {"season_id": "league-a:2025", "name": "2025"},
        {"season_id": "league-a:2026", "name": "2026"},
    ]
    calls = []

    def fake_audit(_database_url, season):
        calls.append(season["season_id"])
        if season["season_id"] == "league-a:2026":
            raise RuntimeError("database detail must not be emitted")
        return {
            "season": {"season_id": season["season_id"]},
            "totals": audit._empty_totals(),
            "teams": [],
            "status": "completed",
        }

    monkeypatch.setenv("PROVIDER_DATABASE_URL", "test://database")
    monkeypatch.setattr(audit, "get_repository_seasons", lambda _url: seasons)
    monkeypatch.setattr(audit, "_audit_season", fake_audit)
    monkeypatch.chdir(tmp_path)

    assert audit.main() == 2
    assert calls == ["league-a:2026", "league-a:2025"]
    report = json.loads(
        (tmp_path / "reports/layer2_real_history_parity/latest.json").read_text()
    )
    assert report["audit_status"] == "incomplete"
    assert report["catalogue_seasons"] == 2
    assert report["completed_seasons"] == 1
    assert report["failed_seasons"] == 1
    assert report["season_errors"] == [{
        "season_id": "league-a:2026",
        "error_type": "RuntimeError",
    }]
    assert report["coverage"]["all_catalogue_seasons_processed"] is False
    assert "database detail" not in json.dumps(report)


def test_empty_catalogue_is_not_reported_as_complete(monkeypatch, tmp_path):
    import json
    import layer2_real_history_parity_audit as audit

    monkeypatch.setenv("PROVIDER_DATABASE_URL", "test://database")
    monkeypatch.setattr(audit, "get_repository_seasons", lambda _url: [])
    monkeypatch.chdir(tmp_path)

    assert audit.main() == 2
    report = json.loads(
        (tmp_path / "reports/layer2_real_history_parity/latest.json").read_text()
    )
    assert report["audit_status"] == "incomplete"
    assert report["catalogue_seasons"] == 0
    assert report["coverage"]["all_catalogue_seasons_processed"] is False


def test_unbounded_season_snapshot_reads_all_fixtures_and_batches_statistics(
    monkeypatch,
):
    from types import SimpleNamespace
    import football_repository as repository

    fixture_ids = [f"fixture:{index}" for index in range(2001)]

    class FakeCursor:
        def __init__(self):
            self.description = []
            self.rows = []
            self.statistic_batch_sizes = []

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, query, params=None):
            normalized = " ".join(query.split())
            if "SELECT DISTINCT t.team_id" in normalized:
                self.description = [SimpleNamespace(name="team_id")]
                self.rows = [("team:home",), ("team:away",)]
            elif "SELECT fixture_id, season_id" in normalized:
                self.description = [SimpleNamespace(name="fixture_id")]
                self.rows = [(fixture_id,) for fixture_id in fixture_ids]
            elif "SELECT statistic_id, fixture_id" in normalized:
                batch_size = len(params or ())
                self.statistic_batch_sizes.append(batch_size)
                self.description = [SimpleNamespace(name="statistic_id")]
                self.rows = [(f"stat:{fixture_id}",) for fixture_id in (params or ())]
            else:
                raise AssertionError(f"Unexpected SQL in snapshot test: {normalized}")

        def fetchall(self):
            return self.rows

    class FakeConnection:
        def __init__(self):
            self.fake_cursor = FakeCursor()

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def cursor(self):
            return self.fake_cursor

    connection = FakeConnection()
    monkeypatch.setattr(repository, "_connect", lambda _url: connection)

    snapshot = repository.get_repository_season_snapshot(
        "test://database", "league:season", fixture_limit=None
    )

    assert len(snapshot["fixtures"]) == 2001
    assert len(snapshot["statistics"]) == 2001
    assert connection.fake_cursor.statistic_batch_sizes == [500, 500, 500, 500, 1]


def test_catalogue_read_failure_writes_incomplete_report(monkeypatch, tmp_path):
    import json
    import layer2_real_history_parity_audit as audit

    monkeypatch.setenv("PROVIDER_DATABASE_URL", "test://database")

    def fail_catalogue(_url):
        raise ConnectionError("credential and host details must not be emitted")

    monkeypatch.setattr(audit, "get_repository_seasons", fail_catalogue)
    monkeypatch.chdir(tmp_path)

    assert audit.main() == 2
    report = json.loads(
        (tmp_path / "reports/layer2_real_history_parity/latest.json").read_text()
    )
    assert report["audit_status"] == "incomplete"
    assert report["catalogue_seasons"] is None
    assert report["catalogue_error_type"] == "ConnectionError"
    assert report["coverage"]["all_catalogue_seasons_processed"] is False
    assert "credential and host details" not in json.dumps(report)


def test_duplicate_fixture_ids_are_excluded_instead_of_last_write_wins():
    from layer2_real_history_parity_audit import _duplicate_fixture_ids, _match_index

    profile = {"matches": [
        {"fixture_id": "provider:fixture-1", "goals_for": 1},
        {"fixture_id": "provider:fixture-1", "goals_for": 9},
        {"fixture_id": "provider:fixture-2", "goals_for": 2},
    ]}
    assert _duplicate_fixture_ids(profile) == ["provider:fixture-1"]
    assert _match_index(profile) == {"provider:fixture-2": profile["matches"][2]}


def test_parity_audit_reports_statistics_missing_from_either_profile():
    from layer2_real_history_parity_audit import _compare_team

    sport = {"matches": [{
        "fixture_id": "canonical:fixture-1", "date": "2026-11-01T12:00:00Z",
        "venue": "home", "opponent_id": "team:away", "goals_for": 2,
        "goals_against": 0, "opponent_strength": 70,
        "statistics": {"Shots on Goal": 5, "Tackles": 12},
    }]}
    neutral = {"matches": [{
        "fixture_id": "canonical:fixture-1", "date": "2026-11-01T12:00:00Z",
        "venue": "home", "opponent_id": "team:away", "goals_for": 2,
        "goals_against": 0, "opponent_strength": 70,
        "statistics": {"Shots on Goal": 5, "Interceptions": 4},
    }]}
    result = _compare_team("team:home", "Home", sport, neutral)
    stats = result["shared_statistics"]
    assert stats["compared"] == 3
    assert stats["matched"] == 1
    assert stats["missing_from_sportmonks"] == [
        {"fixture_id": "canonical:fixture-1", "metric": "Interceptions"}
    ]
    assert stats["missing_from_canonical"] == [
        {"fixture_id": "canonical:fixture-1", "metric": "Tackles"}
    ]
