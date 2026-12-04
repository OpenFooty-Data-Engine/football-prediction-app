"""Regression guard: the app must not own a Sportmonks collection workflow."""

import unittest
from pathlib import Path


class SportmonksCatalogueWorkflowRetirementTests(unittest.TestCase):
    def test_app_does_not_ship_sportmonks_catalogue_sync_workflow(self):
        repository_root = Path(__file__).resolve().parents[1]
        workflow = (
            repository_root
            / ".github"
            / "workflows"
            / "sportmonks-catalogue-sync.yml"
        )
        self.assertFalse(
            workflow.exists(),
            "Football-prediction-app must consume football data only through "
            "OpenFooty-Data-Engine; provider collection belongs in the engine.",
        )


if __name__ == "__main__":
    unittest.main()
