"""The published build identity, from a checkout with an empty static directory.

Streamlit registers its static route when the server boots, so the directory has
to exist before the process starts. The repository ships ``static/.gitkeep`` for
that, and ``start_server.py`` writes ``static/build.json`` before Streamlit is
started, which is what the release verifier reads at ``/app/static/build.json``.
The page no longer publishes anything: a session that had not run yet left a
fresh deployment unidentifiable.
"""

import json
import os
import platform
import unittest
from pathlib import Path
from unittest import mock

import build_info
import start_server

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

    def test_the_startup_hook_publishes_the_identity_when_static_is_missing(self):
        stash = ROOT / f".static-stash-{os.getpid()}"
        executed: list[list[str]] = []
        STATIC_DIR.rename(stash)
        try:
            self.assertFalse(STATIC_DIR.exists(), msg="the checkout still had a static directory")
            with mock.patch.dict(
                os.environ, {"RENDER_GIT_COMMIT": DEPLOYED_COMMIT, "PORT": "12345"}
            ), mock.patch("start_server.os.execvp", lambda file, args: executed.append(list(args))):
                exit_code = start_server.main([])

            self.assertEqual(exit_code, 1, msg="the hook fell through instead of starting Streamlit")
            self.assertEqual(executed, [[
                "streamlit", "run", str(APP_PATH), "--server.address", "0.0.0.0",
                "--server.port", "12345",
            ]])
            self.assertTrue(
                BUILD_DOCUMENT.is_file(),
                msg="the hook did not publish static/build.json before starting Streamlit",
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
