"""Guard the Streamlit transport security configuration."""
from __future__ import annotations

import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]


class StreamlitSecurityConfigTests(unittest.TestCase):
    def test_config_keeps_cors_and_xsrf_enabled(self):
        config = tomllib.loads(
            (ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8")
        )

        server = config.get("server") or {}
        self.assertIs(server.get("enableCORS"), True)
        self.assertIs(server.get("enableXsrfProtection"), True)
        self.assertIs(server.get("headless"), True)

    def test_devcontainer_does_not_disable_transport_protection(self):
        source = (
            ROOT / ".devcontainer" / "devcontainer.json"
        ).read_text(encoding="utf-8").casefold()

        self.assertNotIn("enablexsrfprotection false", source)
        self.assertNotIn("enablecors false", source)


if __name__ == "__main__":
    unittest.main()
