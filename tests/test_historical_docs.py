"""Docs that still name a retired provider must be marked as historical."""
from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"

RETIRED_PROVIDERS = (
    "sportmonks",
    "openfooty_client",
    "free_fixture",
    "api_football",
    "highlightly",
    "livescore",
    "tipmaster",
)
BANNER_MARKER = "**Historical record.**"


class HistoricalDocTests(unittest.TestCase):
    def test_a_doc_naming_a_retired_provider_carries_the_banner(self):
        offenders: list[str] = []
        for path in sorted(DOCS.glob("*.md")):
            text = path.read_text(encoding="utf-8")
            lowered = text.lower()
            names_retired = any(name in lowered for name in RETIRED_PROVIDERS)
            if names_retired and BANNER_MARKER not in text:
                offenders.append(path.name)
        self.assertEqual(
            offenders,
            [],
            msg="Add the historical banner to these docs or drop the retired names.",
        )

    def test_the_architecture_doc_is_not_archived(self):
        # It is the current target architecture, so it must stay discoverable.
        self.assertTrue((DOCS / "OPENFOOTY_ONLY_DATA_ARCHITECTURE.md").exists())


if __name__ == "__main__":
    unittest.main()
