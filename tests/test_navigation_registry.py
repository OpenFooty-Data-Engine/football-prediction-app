"""The navigation registry is the single source of truth for destinations."""
from __future__ import annotations

import unittest
from pathlib import Path

import navigation_registry as registry

ROOT = Path(__file__).resolve().parents[1]


class RegistryIntegrityTests(unittest.TestCase):
    def test_every_page_file_exists(self):
        for page in registry.PAGES:
            self.assertTrue((ROOT / page.file).is_file(), page.file)

    def test_keys_urls_and_titles_are_unique(self):
        self.assertEqual(len({page.key for page in registry.PAGES}), len(registry.PAGES))
        self.assertEqual(len({page.url_path for page in registry.PAGES}), len(registry.PAGES))
        self.assertEqual(len({page.title for page in registry.PAGES}), len(registry.PAGES))

    def test_exactly_one_default_page_answers_on_the_root_url(self):
        defaults = [page for page in registry.PAGES if page.default]
        self.assertEqual(len(defaults), 1)
        self.assertEqual(defaults[0].url_path, "")
        self.assertEqual(defaults[0].href, "/")

    def test_every_workspace_has_at_least_one_page(self):
        for workspace in registry.WORKSPACES:
            self.assertTrue(registry.pages_for(workspace), workspace)

    def test_every_page_has_a_description_and_keywords(self):
        for page in registry.PAGES:
            self.assertGreaterEqual(len(page.description), 40, page.key)
            self.assertTrue(page.keywords, page.key)

    def test_labels_fit_the_phone_sidebar(self):
        # The sidebar container is 318 pixels wide at 390; 40 characters is the
        # measured budget from tests/test_mobile_layout.py.
        for page in registry.PAGES:
            self.assertLessEqual(len(page.title), 40, page.title)

    def test_the_original_seven_urls_are_unchanged(self):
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


class BreadcrumbTests(unittest.TestCase):
    def test_the_root_page_has_no_breadcrumb(self):
        self.assertEqual(registry.breadcrumb_trail("home"), ())

    def test_every_other_trail_starts_at_home_and_ends_current(self):
        for page in registry.PAGES:
            if page.key == "home":
                continue
            trail = registry.breadcrumb_trail(page.key)
            self.assertEqual(trail[0], ("Home", "/"))
            self.assertEqual(trail[-1], (page.title, None))
            self.assertIn(page.workspace, [label for label, _ in trail])

    def test_a_parent_chain_replaces_the_workspace_step(self):
        trail = registry.breadcrumb_trail("lab", parent=("Match Centre", "/Match_Centre?fixture=1"))
        self.assertEqual(
            trail,
            (
                ("Home", "/"),
                ("Match Centre", "/Match_Centre?fixture=1"),
                ("Prediction Lab", None),
            ),
        )

    def test_an_unknown_key_still_returns_a_usable_trail(self):
        self.assertEqual(registry.breadcrumb_trail("missing"), (("Home", "/"),))


class DockTests(unittest.TestCase):
    def test_the_more_sheet_lists_every_secondary_destination(self):
        listed = {key for key, _label, _href in registry.dock_more_items()}
        expected = {page.key for page in registry.PAGES} - {"home", "fixtures", "lab", "search"}
        self.assertEqual(listed, expected)

    def test_more_sheet_links_are_stable_urls(self):
        for key, label, href in registry.dock_more_items():
            self.assertEqual(href, registry.href_for(key))
            self.assertTrue(href.startswith("/"))
            self.assertTrue(label)
