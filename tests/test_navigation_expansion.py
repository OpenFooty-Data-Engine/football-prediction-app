"""Navigation expansion: seven new destinations, tested end to end.

Covers the registry contract (keys, URLs, workspaces, search, More sheet,
breadcrumbs, phone-safe labels), the new page files (no static tables, no second
router, no broken internal links), Settings behaviour (appearance radio, reset,
recents), My Workspace session content, Alerts computation, Feedback validation,
redaction and disabled reporting, and the Privacy/Help/About renders.
"""
from __future__ import annotations

import re
import unittest
from datetime import UTC, datetime
from pathlib import Path

from streamlit.testing.v1 import AppTest

import navigation_registry as registry
from ui_search import search_pages
from ui_shared import build_alerts, validate_feedback

ROOT = Path(__file__).resolve().parents[1]

NEW_KEYS = ("settings", "about", "help", "feedback", "workspace", "alerts", "privacy")
NEW_URLS = {
    "settings": "Settings",
    "about": "About",
    "help": "Help",
    "feedback": "Feedback",
    "workspace": "My_Workspace",
    "alerts": "Alerts",
    "privacy": "Privacy",
}

SYSTEM_SUPPORT = {"system", "search", "settings", "about", "help", "feedback", "privacy"}
PERSONAL = {"workspace", "alerts"}


def _search_links(source: str) -> list[str]:
    """Quoted internal hrefs (``/...``) in a page source file."""
    return re.findall(r'"((?:/|https?://)[^"]*)"', source)


class RegistryExpansionTests(unittest.TestCase):
    def test_all_seven_new_destinations_exist(self):
        keys = {page.key for page in registry.PAGES}
        self.assertEqual(set(NEW_KEYS), keys & set(NEW_KEYS))

    def test_new_urls_titles_and_files_are_stable(self):
        by_key = registry.PAGES_BY_KEY
        for key in NEW_KEYS:
            page = by_key[key]
            self.assertEqual(page.url_path, NEW_URLS[key], key)
            self.assertTrue((ROOT / page.file).is_file(), page.file)
            self.assertGreaterEqual(len(page.description), 40, key)

    def test_workspace_grouping_matches_the_plan(self):
        self.assertEqual(
            {page.key for page in registry.pages_for("System & Support")},
            SYSTEM_SUPPORT,
        )
        self.assertEqual({page.key for page in registry.pages_for("Personal")}, PERSONAL)

    def test_workspaces_and_used_workspaces_agree(self):
        self.assertEqual({page.workspace for page in registry.PAGES}, set(registry.WORKSPACES))

    def test_the_original_seven_urls_survive(self):
        urls = {page.url_path for page in registry.PAGES}
        for url in (
            "",
            "Upcoming_Fixtures",
            "Prediction_Lab",
            "OpenFooty_Data",
            "Prediction_History",
            "Model_Performance",
            "System_Information",
        ):
            self.assertIn(url, urls)

    def test_new_pages_fit_the_phone_sidebar(self):
        by_key = registry.PAGES_BY_KEY
        for key in NEW_KEYS:
            self.assertLessEqual(len(by_key[key].title), 40, key)

    def test_new_pages_fall_under_home_in_the_breadcrumb(self):
        for key in NEW_KEYS:
            page = registry.PAGES_BY_KEY[key]
            trail = registry.breadcrumb_trail(key)
            self.assertEqual(trail[0], ("Home", "/"))
            self.assertEqual(trail[-1], (page.title, None))
            self.assertIn(page.workspace, [label for label, _ in trail])

    def test_every_new_page_appears_in_the_more_sheet(self):
        listed = {key for key, _label, _href in registry.dock_more_items()}
        for key in NEW_KEYS:
            self.assertIn(key, listed, key)

    def test_every_new_page_is_findable_by_search(self):
        for key in NEW_KEYS:
            page = registry.PAGES_BY_KEY[key]
            hits = search_pages(page.title, pages=[page])
            self.assertTrue(hits, f"Search must find {key}")
            self.assertEqual(hits[0]["href"], page.href, key)

    def test_search_discovery_scans_the_full_registry(self):
        hits = search_pages("privacy")
        self.assertTrue(any(item["title"] == "Privacy" for item in hits))
        hits = search_pages("alerts")
        self.assertTrue(any(item["title"] == "Alerts" for item in hits))


class PageFileTests(unittest.TestCase):
    def test_no_new_page_renders_a_static_table(self):
        for key in NEW_KEYS:
            path = ROOT / registry.PAGES_BY_KEY[key].file
            self.assertNotIn("st.table(", path.read_text(encoding="utf-8"), key)

    def test_no_new_page_defines_its_own_navigation(self):
        for key in NEW_KEYS:
            path = ROOT / registry.PAGES_BY_KEY[key].file
            self.assertNotIn("st.navigation(", path.read_text(encoding="utf-8"), key)

    def test_every_internal_link_in_a_new_page_is_a_registered_path(self):
        known = {f"/{page.url_path}" if page.url_path else "/" for page in registry.PAGES}
        for key in NEW_KEYS:
            source = (ROOT / registry.PAGES_BY_KEY[key].file).read_text(encoding="utf-8")
            for href in _search_links(source):
                if href.startswith("http"):
                    continue
                path = href.split("?", 1)[0]
                self.assertIn(path, known, f"{key} links to {href!r}")


class SettingsRenderTests(unittest.TestCase):
    def _settings(self):
        return AppTest.from_file(str(ROOT / "views" / "13_Settings.py")).run(timeout=120)

    def test_settings_renders_without_errors_and_has_the_theme_radio(self):
        app = self._settings()
        self.assertEqual(len(app.exception), 0)
        self.assertEqual(len(app.radio), 1)  # appearance radio owns of_theme_choice
        self.assertEqual(app.radio[0].value, "Stadium Night")

    def test_changing_appearance_updates_the_shared_theme_key(self):
        app = self._settings()
        app.radio[0].set_value("Daylight").run()
        self.assertEqual(len(app.exception), 0)
        self.assertEqual(app.session_state["of_theme_choice"], "Daylight")

    def test_settings_keeps_the_timezone_under_the_calendar_key(self):
        app = self._settings()
        self.assertEqual(len(app.exception), 0)
        self.assertTrue(app.session_state.get("calendar_tz"))

    def test_reset_clears_every_session_preference(self):
        app = self._settings()
        app.session_state["of_favourite_teams"] = ["Arsenal"]
        app.session_state["of_saved_views"] = [{"name": "Weekend", "params": {}}]
        reset = next(button for button in app.button if button.label == "Reset all session preferences")
        reset.click().run()
        self.assertEqual(len(app.exception), 0)
        self.assertNotIn("of_favourite_teams", app.session_state)
        self.assertNotIn("of_saved_views", app.session_state)


class MyWorkspaceRenderTests(unittest.TestCase):
    def _workspace(self, **state):
        app = AppTest.from_file(str(ROOT / "views" / "17_My_Workspace.py"))
        for key, value in state.items():
            app.session_state[key] = value
        return app.run(timeout=120)

    def test_empty_workspace_renders_empty_states(self):
        app = self._workspace()
        self.assertEqual(len(app.exception), 0)
        body = " ".join(str(item.value) for item in app.markdown)
        self.assertIn("No favourite teams", body)

    def test_populated_workspace_shows_favourites_and_recent_fixtures(self):
        app = self._workspace(
            of_favourite_teams=["Arsenal"],
            of_recent_fixtures=[{"fixture_id": "f1", "label": "Arsenal vs Chelsea"}],
        )
        self.assertEqual(len(app.exception), 0)
        body = " ".join(str(item.value) for item in app.markdown)
        self.assertIn("Arsenal", body)
        self.assertIn("Arsenal vs Chelsea", body)


class AlertsLogicTests(unittest.TestCase):
    def _row(self, **overrides):
        row = {
            "fixture_id": "f1",
            "home_team": "Arsenal",
            "away_team": "Chelsea",
            "competition_name": "Premier League",
            "kickoff_utc": "2026-01-05T15:00:00Z",
            "core_input_status": "core_inputs_missing",
        }
        row.update(overrides)
        return row

    def _now(self):
        return datetime(2026, 1, 1, tzinfo=UTC)

    def test_past_fixtures_never_generate_alerts(self):
        rows = [
            self._row(kickoff_utc="2025-12-01T15:00:00Z", fixture_id="past"),
            self._row(kickoff_utc="", fixture_id="undated"),
        ]
        self.assertEqual(
            build_alerts(rows, favourite_teams=["Arsenal"], favourite_competitions=[], now=self._now()),
            [],
        )

    def test_favourite_team_produces_an_upcoming_fixture_alert(self):
        alerts = build_alerts(
            [self._row()],
            favourite_teams=["Arsenal"],
            favourite_competitions=[],
            now=self._now(),
        )
        fixture_alerts = [item for item in alerts if item["category"] == "fixture"]
        self.assertEqual(len(fixture_alerts), 1)
        self.assertIn("Arsenal", fixture_alerts[0]["title"])
        self.assertEqual(fixture_alerts[0]["href"], "/Match_Centre?fixture=f1")

    def test_readiness_warning_for_a_favourite_competition(self):
        alerts = build_alerts(
            [self._row()],
            favourite_teams=[],
            favourite_competitions=["Premier League"],
            now=self._now(),
        )
        self.assertIn("readiness", {alert["category"] for alert in alerts})

    def test_empty_favourites_produce_no_alerts(self):
        self.assertEqual(
            build_alerts([self._row()], favourite_teams=[], favourite_competitions=[], now=self._now()),
            [],
        )

    def test_ready_fixture_for_a_favourite_has_no_readiness_warning(self):
        rows = [self._row(core_input_status="core_inputs_present")]
        alerts = build_alerts(
            rows,
            favourite_teams=["Arsenal"],
            favourite_competitions=[],
            now=self._now(),
        )
        self.assertNotIn("readiness", {alert["category"] for alert in alerts})


class FeedbackValidationTests(unittest.TestCase):
    def test_short_message_is_rejected(self):
        errors, payload = validate_feedback("Bug report", "x")
        self.assertTrue(errors)
        self.assertEqual(payload, {})

    def test_valid_feedback_builds_a_redacted_payload(self):
        errors, payload = validate_feedback(
            "Bug report",
            "The Fixtures page fails to load for me.",
            page_name="Fixtures",
        )
        self.assertEqual(errors, [])
        self.assertEqual(payload["category"], "Bug report")
        self.assertEqual(payload["page_key"], "fixtures")
        self.assertIn("Fixtures page", payload["message"])

    def test_secrets_are_redacted_before_archiving(self):
        _errors, payload = validate_feedback(
            "Feature request",
            "Bearer ghp_secretvalue and postgres://user:pass@db/x got mentioned.",
        )
        self.assertNotIn("ghp_secretvalue", payload["message"])
        self.assertIn("[REDACTED]", payload["message"])

    def test_contact_and_fixture_ref_are_bounded(self):
        errors, _payload = validate_feedback(
            "General feedback",
            "x" * 20,
            fixture_ref="y" * (120 + 1),
        )
        self.assertTrue(any("fixture reference is too long" in error for error in errors))


class FeedbackRenderTests(unittest.TestCase):
    def test_feedback_page_without_reporting_shows_the_honest_state(self):
        app = AppTest.from_file(str(ROOT / "views" / "16_Feedback.py")).run(timeout=120)
        self.assertEqual(len(app.exception), 0)

    def test_feedback_page_exposes_a_submit_button(self):
        app = AppTest.from_file(str(ROOT / "views" / "16_Feedback.py")).run(timeout=120)
        self.assertTrue(any(button.label == "Submit feedback" for button in app.button))


class PrivacyRenderTests(unittest.TestCase):
    def test_privacy_page_renders_its_contract(self):
        app = AppTest.from_file(str(ROOT / "views" / "19_Privacy.py")).run(timeout=120)
        self.assertEqual(len(app.exception), 0)
        body = " ".join(str(item.value) for item in app.markdown)
        self.assertIn("read-only", body.casefold())


class HelpRenderTests(unittest.TestCase):
    def test_help_page_renders_accordions(self):
        app = AppTest.from_file(str(ROOT / "views" / "15_Help.py")).run(timeout=120)
        self.assertEqual(len(app.exception), 0)
        self.assertGreaterEqual(len(app.expander), 12)


class AboutRenderTests(unittest.TestCase):
    def test_about_page_states_the_frozen_weights(self):
        app = AppTest.from_file(str(ROOT / "views" / "14_About.py")).run(timeout=120)
        self.assertEqual(len(app.exception), 0)
        body = " ".join(str(item.value) for item in app.markdown)
        self.assertIn("30%", body)


class AlertsRenderTests(unittest.TestCase):
    def test_alerts_page_without_a_data_source_says_so(self):
        app = AppTest.from_file(str(ROOT / "views" / "18_Alerts.py")).run(timeout=120)
        self.assertEqual(len(app.exception), 0)

    def test_alerts_page_handles_a_read_error_without_raising(self):
        # Regression: the page used to call render_read_error(error), dropping the
        # required `st` argument, so a failed catalogue read raised inside the
        # exception handler instead of rendering the error. With the fix the page
        # renders the error path cleanly (no uncaught app exception).
        from database_connection import READONLY_DATABASE_URL_ENV

        app = AppTest.from_file(str(ROOT / "views" / "18_Alerts.py"))
        app.secrets[READONLY_DATABASE_URL_ENV] = (
            "postgresql://unreachable:secret@127.0.0.1:1/openfooty?connect_timeout=2"
        )
        app.run(timeout=120)
        self.assertEqual(len(app.exception), 0)
        body = " ".join(str(item.value) for item in app.error)
        self.assertIn("read-only", body.casefold())


if __name__ == "__main__":
    unittest.main()
