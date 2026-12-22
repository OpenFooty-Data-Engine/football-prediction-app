"""Single source for the deployment build tag.

The Streamlit caption and the readiness heartbeat report the same value, so the
deployment probe can tie a heartbeat to the build that produced it.
"""
from __future__ import annotations

BUILD_TAG = "openfooty-neon-picker 2026-12-21"
