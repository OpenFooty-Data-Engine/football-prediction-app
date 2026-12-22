"""The published build identity, from a checkout with an empty static directory.

Streamlit resolves its static route when the server boots, so the directory has
to exist before the process starts: one created later by the application is not
served. The repository therefore ships ``static/.gitkeep``, and the app writes
``static/build.json`` on every run, which is what the release verifier reads at
``/app/static/build.json``.
"""

import json
import os
import platform
import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

import build_info

ROOT = Path(__file__).resolve().parents[1]
APP_PATH = ROOT / "app.py"
STATIC_DIR = ROOT / "static"
BUILD_DOCUMENT = STATIC_DIR / "build.json"

DEPLOYED_COMMIT = "80e158d3ad4adc7c7715ea12aefffc5360c60f0c"


class BuildIdentityStaticServingTests(unittest.TestCase):
    def test_the_repository_ships_the_static_directory_streamlit_serves(self):
        self.assertTrue(
            (STATIC_DIR / ".gitkeep").is_file(),
            msg=(
                "static/ is missing from the checkout, so Streamlit never registers "
                "the /app/static route and the build identity is unreachable."
            ),
        )
        config = (ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8")
        self.assertIn(
            "enableStaticServing = true",
            config,
            msg="Static file serving is off, so /app/static/build.json cannot answer.",
        )

    def test_the_app_publishes_the_identity_when_static_is_missing_at_startup(self):
        stash = ROOT / f".static-stash-{os.getpid()}"
        STATIC_DIR.rename(stash)
        try:
            self.assertFalse(STATIC_DIR.exists(), msg="the checkout still had a static directory")
            with mock.patch.dict(os.environ, {"RENDER_GIT_COMMIT": DEPLOYED_COMMIT}):
                app = AppTest.from_file(str(APP_PATH)).run(timeout=60)

            self.assertEqual(
                len(app.exception),
                0,
                msg="The app raised during a startup with no static directory.",
            )
            self.assertTrue(
                any("Deployment build" in str(item.value) for item in app.caption),
                msg="The app did not announce its deployment build.",
            )
            self.assertTrue(
                BUILD_DOCUMENT.is_file(),
                msg="The app did not publish static/build.json for the static route.",
            )
            document = json.loads(BUILD_DOCUMENT.read_text(encoding="utf-8"))
        finally:
            if STATIC_DIR.exists():
                for leftover in STATIC_DIR.iterdir():
                    leftover.unlink()
                STATIC_DIR.rmdir()
            stash.rename(STATIC_DIR)

        self.assertEqual(set(document), set(build_info.PUBLIC_IDENTITY_KEYS))
        self.assertEqual(document["schema"], "openfooty.build.v1")
        self.assertEqual(document["commit"], DEPLOYED_COMMIT)
        self.assertEqual(document["python"], platform.python_version())
        self.assertEqual(document["environment"], "render")


if __name__ == "__main__":
    unittest.main()
