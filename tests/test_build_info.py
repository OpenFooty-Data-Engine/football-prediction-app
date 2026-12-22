"""The build identity must name the deployed commit, not a hand-written date."""
from __future__ import annotations

import unittest

from build_info import BUILD_TAG, build_identity, normalise_commit

COMMIT = "8f7c006009152f838970097da8bfc5f098faf084"


class BuildIdentityTests(unittest.TestCase):
    def test_the_render_commit_becomes_the_build_tag(self):
        identity = build_identity(
            {
                "RENDER_GIT_COMMIT": COMMIT.upper(),
                "RENDER_SERVICE_NAME": "openfooty-football-prediction-app",
                "RENDER_GIT_BRANCH": "main",
            }
        )

        self.assertEqual(identity["commit"], COMMIT)
        self.assertEqual(identity["commit_short"], COMMIT[:12])
        self.assertEqual(identity["build_tag"], f"openfooty-neon-picker {COMMIT[:12]}")
        self.assertEqual(identity["service"], "openfooty-football-prediction-app")
        self.assertEqual(identity["branch"], "main")

    def test_an_unidentified_checkout_never_claims_a_commit(self):
        identity = build_identity({})

        self.assertEqual(identity["commit"], "")
        self.assertEqual(identity["build_tag"], "openfooty-neon-picker unknown-commit")

    def test_a_value_that_is_not_a_commit_is_rejected(self):
        for value in ("2026-12-21", "not-a-commit", "abc", "z" * 40, ""):
            self.assertEqual(normalise_commit(value), "", msg=value)
        self.assertEqual(normalise_commit(COMMIT[:7]), COMMIT[:7])

    def test_the_module_constant_is_derived_not_dated(self):
        self.assertRegex(BUILD_TAG, r"^openfooty-neon-picker (unknown-commit|[0-9a-f]{12})$")
        self.assertNotRegex(BUILD_TAG, r"20\d\d-\d\d-\d\d")


if __name__ == "__main__":
    unittest.main()
