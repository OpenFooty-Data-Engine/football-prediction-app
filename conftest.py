"""Keep the repository root importable for tests.

Tests live under ``tests/`` but import the application modules by name. Putting
the root on ``sys.path`` makes that work for ``pytest``, ``python -m pytest`` and
``unittest discover`` alike.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
