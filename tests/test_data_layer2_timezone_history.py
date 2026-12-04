from data_layer2 import collect_team_profile


class FakeAPIFootballClient:
    def __init__(self):
        self.statistics_calls = []

    def last_fixtures(self, *_args, **_kwargs):
        return [
            {
                "fixture": {"id": 1, "date": "2026-11-30T18:00:00", "status": {"short": "FT"}},
                "teams": {"home": {"id": 10, "name": "Home"}, "away": {"id": 20, "name": "Away"}},
                "goals": {"home": 2, "away": 1},
            },
            {
                "fixture": {"id": 2, "date": "2026-11-29T18:00:00Z", "status": {"short": "FT"}},
                "teams": {"home": {"id": 10, "name": "Home"}, "away": {"id": 21, "name": "Away 2"}},
                "goals": {"home": 1, "away": 0},
            },
            {
                "fixture": {"id": 3, "date": "not-a-date", "status": {"short": "FT"}},
                "teams": {"home": {"id": 10, "name": "Home"}, "away": {"id": 22, "name": "Away 3"}},
                "goals": {"home": 3, "away": 0},
            },
        ]

    def fixture_statistics(self, fixture_id):
        self.statistics_calls.append(fixture_id)
        return []

    def injuries(self, *_args):
        return []

    def next_fixture(self, *_args, **_kwargs):
        return None


def test_profile_excludes_naive_and_invalid_kickoffs_from_recent_history(monkeypatch):
    import data_layer2

    monkeypatch.setattr(data_layer2, "analyze_form", lambda _matches: {})
    monkeypatch.setattr(data_layer2, "analyze_tactics", lambda _matches: {
        "playing_style": 50, "defensive_structure": 50, "attacking_approach": 50,
    })
    monkeypatch.setattr(data_layer2, "summarize_injuries", lambda _rows: {
        "player_availability": 50,
    })
    monkeypatch.setattr(data_layer2, "summarize_lineups", lambda _rows: {})
    monkeypatch.setattr(data_layer2, "venue_rating", lambda _matches, _venue: 50)

    client = FakeAPIFootballClient()
    profile = collect_team_profile(
        client, {"id": 10, "name": "Home"}, 39, 2026, {}, include_match_statistics=True
    )

    assert [match["fixture_id"] for match in profile["matches"]] == [2]
    assert client.statistics_calls == [2]
    assert profile["data_quality"]["matches_returned"] == 1
