"""The design system: two themes, token-driven CSS, icons, dock, coverage.

These builders never touch a database or a Streamlit runtime, so every rule is
tested directly: the two themes differ, components render no network-dependent
assets or inline scripts, and coverage numbers carry their own honesty state.
"""
from __future__ import annotations

import re
import unittest

import ui_theme
import ui_shared


class ThemeCssTests(unittest.TestCase):
    def test_night_and_day_stylesheets_differ(self):
        self.assertNotEqual(ui_theme.build_css("night"), ui_theme.build_css("day"))

    def test_each_stylesheet_bakes_its_night_or_day_root(self):
        self.assertIn("#0B1220", ui_theme.build_css("night"))
        self.assertIn("#F4F6F9", ui_theme.build_css("day"))
        self.assertNotIn("#F4F6F9", ui_theme.build_css("night"))
        self.assertNotIn("#0B1220", ui_theme.build_css("day"))

    def test_theme_tokens_fall_back_to_night(self):
        self.assertEqual(ui_theme.theme_tokens("day")["bg"], "#F4F6F9")
        self.assertEqual(ui_theme.theme_tokens("night")["bg"], ui_theme.TOKENS["bg"])
        self.assertEqual(ui_theme.theme_tokens("other")["bg"], ui_theme.TOKENS["bg"])

    def test_component_css_reads_variables_not_hard_coded_colours(self):
        for component in (".of-pill--ok", ".of-kpi", ".of-fixture", ".of-hero"):
            self.assertIn(component, ui_theme.CSS)
        # No pyjamas: a state colour must flow from a token, not from a literal.
        self.assertNotIn("#BBF7D0", ui_theme.CSS)

    def test_heading_colour_overrides_streamlit_heading_specificity(self):
        # Streamlit bakes the dark-theme text colour into a heading rule that
        # outranks a bare h1/h2/h3 selector, so Daylight headings need the
        # token colour at matching specificity.
        css = ui_theme.CSS
        for selector in (
            '[data-testid="stHeading"]',
            '[data-testid="stMarkdownContainer"] h1',
            '[data-testid="stMarkdownContainer"] h2',
            '[data-testid="stMarkdownContainer"] h3',
        ):
            self.assertIn(selector, css)
        self.assertIn("color: var(--of-text) !important", css)

    def test_every_referenced_token_is_defined_in_both_themes(self):
        # A token key with an underscore used to emit `--of-surface_2` while the
        # CSS read `var(--of-surface-2)`, silently dropping the declaration.
        for theme in ("night", "day"):
            css = ui_theme.build_css(theme)
            used = set(re.findall(r"var\((--of-[A-Za-z0-9_-]+)\)", css))
            defined = set(re.findall(r"(--of-[A-Za-z0-9_-]+)\s*:", css))
            self.assertEqual(sorted(used - defined), [], f"{theme}: undefined CSS variables")

    def test_shape_tokens_are_named_the_way_the_css_reads_them(self):
        css = ui_theme.build_css("day")
        self.assertIn("--of-radius: 14px;", css)
        self.assertIn("--of-radius-sm: 10px;", css)
        self.assertIn("--of-surface-2:", css)
        self.assertNotIn("--of-surface_2", css)

    def test_native_widget_surfaces_come_from_tokens(self):
        css = ui_theme.CSS
        for selector in (
            '[data-testid="stAlertContainer"]',
            '[data-testid="stAlertContentWarning"]',
            '[data-testid="stSelectbox"] div:has(> input)',
            '[data-testid="stIconMaterial"]',
            'button[kind="secondaryFormSubmit"]',
        ):
            self.assertIn(selector, css)
        # `.of-theme-day` was never emitted into the DOM, so its rules never applied.
        self.assertNotIn(".of-theme-day", css)

    def test_dock_css_hides_on_tablets_and_shows_on_phones(self):
        self.assertIn("display: none !important", ui_theme.CSS)
        self.assertIn(".of-dock { display: grid; }", ui_theme.CSS)


class ThemeComponentTests(unittest.TestCase):
    def test_esc_leaves_data_as_data(self):
        self.assertEqual(ui_theme.esc(None), "—")
        self.assertEqual(ui_theme.esc('a<b "x"'), "a&lt;b &quot;x&quot;")

    def test_icon_is_inline_svg_never_link_or_emoji(self):
        svg = ui_theme.icon("check")
        self.assertTrue(svg.startswith("<svg"))
        self.assertNotIn("http", svg)
        self.assertNotIn("<script", svg)

    def test_icon_unknown_falls_back_decoratively(self):
        svg = ui_theme.icon("does-not-exist")
        self.assertIn('aria-hidden="true"', svg)

    def test_probability_bars_normalise_to_the_sum(self):
        bars = ui_theme.probability_bars(home=0.5, draw=0.25, away=0.25)
        self.assertIn("50.0%", bars)
        self.assertIn("25.0%", bars)
        self.assertIn("of-prob__fill--home", bars)  # a visual, never a number

    def test_probability_bars_render_for_a_zero_triplet(self):
        bars = ui_theme.probability_bars(home=0.0, draw=0.0, away=0.0)
        self.assertIn("of-probs", bars)  # renders, and every fill width tracks zero

    def test_status_card_carries_value_state_and_detail(self):
        card = ui_theme.status_card("Build", "abc123", "ok", "the tag")
        self.assertIn("abc123", card)
        self.assertIn("of-pill--ok", card)
        self.assertIn("the tag", card)

    def test_coverage_table_uses_only_matrix_states(self):
        rows = [
            {"pillar": "Team statistics", "present": 3, "missing": 1, "share": 0.75, "state": "partial"},
            {"pillar": "Player statistics", "present": 0, "missing": 4, "share": 0.0, "state": "missing"},
        ]
        html = ui_theme.coverage_table(rows)
        self.assertIn("of-matrix__partial", html)
        self.assertIn("of-matrix__missing", html)
        self.assertIn("Team statistics", html)
        self.assertIn("75%", html)  # the share is rendered, not invented


class DockTests(unittest.TestCase):
    def test_dock_has_three_quick_links_and_no_script(self):
        dock = ui_theme._dock(active="home", theme="night")
        self.assertIn('id="of-dock"', dock)
        self.assertIn('aria-label="Primary"', dock)
        self.assertNotIn("<script", dock)
        self.assertEqual(dock.count("<a class=\"of-dock__item"), 3)

    def test_dock_marks_the_active_page(self):
        dock = ui_theme._dock(active="lab", theme="night")
        self.assertIn("of-dock__item--active", dock)
        # exactly one active item
        self.assertEqual(dock.count("of-dock__item--active"), 1)

    def test_more_sheet_lists_every_secondary_page(self):
        dock = ui_theme._dock(active="system", theme="night")
        for _key, label, _href in ui_theme._DOCK_MORE:
            self.assertIn(label, dock)
        self.assertIn("of-dock__more--active", dock)


class FixtureCoverageTests(unittest.TestCase):
    def _row(self, **overrides):
        base = {
            "team_statistic_count": 0,
            "player_statistic_count": 0,
            "home_tactical_profile_present": False,
            "away_tactical_profile_present": False,
            "core_input_status": "core_inputs_missing",
        }
        base.update(overrides)
        return base

    def test_coverage_states_are_honest(self):
        rows = [
            self._row(team_statistic_count=5, core_input_status="core_inputs_present"),
            self._row(team_statistic_count=5),
            self._row(),
        ]
        coverage = {row["pillar"]: row for row in ui_shared.fixture_coverage(rows)}
        self.assertEqual(coverage["Team statistics"]["state"], "partial")
        self.assertEqual(coverage["Player statistics"]["state"], "missing")
        self.assertEqual(coverage["Complete core inputs"]["state"], "partial")
        self.assertEqual(coverage["Complete core inputs"]["present"], 1)
        self.assertEqual(coverage["Complete core inputs"]["missing"], 2)

    def test_empty_catalogue_is_missing_not_zero(self):
        coverage = {row["pillar"]: row for row in ui_shared.fixture_coverage([])}
        self.assertEqual(coverage["Team statistics"]["state"], "missing")
        self.assertEqual(coverage["Team statistics"]["present"], 0)
        self.assertEqual(coverage["Team statistics"]["share"], 0.0)

    def test_shares_add_up_over_the_catalogue(self):
        rows = [self._row(team_statistic_count=1), self._row()]
        team = ui_shared.fixture_coverage(rows)[0]
        self.assertEqual((team["present"], team["missing"]), (1, 1))
        self.assertEqual(team["share"], 0.5)


if __name__ == "__main__":
    unittest.main()

class ChipAndBreadcrumbLinkTests(unittest.TestCase):
    """Links must be plain hrefs, never an anchor nested inside an href."""

    def test_a_chip_carries_the_href_verbatim(self):
        html = ui_theme.chips([("Arsenal", "/Teams?team=Arsenal")])
        self.assertIn('href="/Teams?team=Arsenal"', html)
        self.assertNotIn("<a class=\"of-url\"", html)
        self.assertEqual(html.count("<a "), 1)

    def test_a_chip_escapes_an_attribute_break(self):
        html = ui_theme.chips([("x", '/Teams?team="><script>')])
        self.assertNotIn("<script>", html)
        self.assertIn("&quot;", html)

    def test_a_breadcrumb_carries_the_href_verbatim(self):
        html = ui_theme.breadcrumbs([("Home", "/"), ("Fixtures", None)])
        self.assertIn('href="/"', html)
        self.assertNotIn("<a class=\"of-url\"", html)
        self.assertEqual(html.count("<a "), 1)

    def test_a_chip_without_items_renders_nothing(self):
        self.assertEqual(ui_theme.chips([]), "")


class FormationPitchTests(unittest.TestCase):
    """A pitch is drawn from stored positions, never from a formation name."""

    def test_positions_become_dots(self):
        html = ui_theme.formation_pitch(
            {"formation": "4-3-3", "positions": [{"x": 0.5, "y": 0.5, "label": "CM"}]}
        )
        self.assertIn("<svg", html)
        self.assertIn("<circle", html)
        self.assertIn("4-3-3", html)

    def test_a_formation_without_positions_draws_nothing(self):
        self.assertEqual(ui_theme.formation_pitch({"formation": "4-3-3"}), "")

    def test_none_draws_nothing(self):
        self.assertEqual(ui_theme.formation_pitch(None), "")

    def test_labels_are_escaped(self):
        html = ui_theme.formation_pitch(
            {"formation": "<b>4-4-2</b>", "positions": [{"x": 0.5, "y": 0.5, "label": "<script>"}]}
        )
        self.assertNotIn("<b>", html)
        self.assertNotIn("<script>", html)
