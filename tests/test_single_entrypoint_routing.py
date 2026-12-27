"""Every request must run ``app.py``: one navigation, one startup guard.

Streamlit serves a ``pages/`` directory by running the page file directly, which
bypasses the entry point: deep links then render with the stock sidebar, no
startup guard and no build footer. Keeping the page files in ``views/`` leaves
``st.navigation`` as the only router.
"""
from __future__ import annotations

import unittest
from pathlib import Path

from navigation_registry import PAGES, WORKSPACES

ROOT = Path(__file__).resolve().parents[1]


class SingleEntrypointTests(unittest.TestCase):
    def test_there_is_no_pages_directory(self):
        self.assertFalse((ROOT / "pages").exists())

    def test_every_registered_page_is_a_file_under_views(self):
        for page in PAGES:
            path = ROOT / page.file
            self.assertTrue(path.is_file(), page.file)
            self.assertEqual(path.parent.name, "views", page.file)

    def test_the_entrypoint_is_the_only_router(self):
        source = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("st.navigation(", source)
        for page in PAGES:
            text = (ROOT / page.file).read_text(encoding="utf-8")
            self.assertNotIn("st.navigation(", text, page.file)

    def test_urls_are_unique_and_one_page_is_the_default(self):
        urls = [page.url_path for page in PAGES]
        self.assertEqual(len(urls), len(set(urls)))
        self.assertEqual([page.default for page in PAGES].count(True), 1)
        self.assertEqual(PAGES[0].url_path, "")

    def test_every_workspace_is_used(self):
        used = {page.workspace for page in PAGES}
        self.assertEqual(used, set(WORKSPACES))


if __name__ == "__main__":
    unittest.main()
