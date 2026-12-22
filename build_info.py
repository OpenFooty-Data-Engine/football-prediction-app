"""Single source for the deployment build identity.

The Streamlit caption and the readiness heartbeat report the same values, so the
deployment probe can tie a heartbeat to the commit that produced it. The commit
is read from the host, never hand-maintained: a build tag edited by hand goes
stale the moment the next commit lands, and then the heartbeat names a build
that is no longer deployed.
"""
from __future__ import annotations

import os
from collections.abc import Mapping

RELEASE_NAME = "openfooty-neon-picker"

_COMMIT_ENV_VARS = ("RENDER_GIT_COMMIT", "OPENFOOTY_BUILD_COMMIT", "GITHUB_SHA")
_SERVICE_ENV_VARS = ("RENDER_SERVICE_NAME", "OPENFOOTY_BUILD_SERVICE")
_BRANCH_ENV_VARS = ("RENDER_GIT_BRANCH", "OPENFOOTY_BUILD_BRANCH")


def _first_value(environment: Mapping[str, str], names: tuple[str, ...]) -> str:
    for name in names:
        value = str(environment.get(name) or "").strip()
        if value:
            return value
    return ""


def normalise_commit(value: str) -> str:
    """A lowercase hex commit, or an empty string when the value is not one."""
    text = str(value or "").strip().lower()
    if len(text) < 7 or len(text) > 64:
        return ""
    if any(character not in "0123456789abcdef" for character in text):
        return ""
    return text


def build_identity(environment: Mapping[str, str] | None = None) -> dict[str, str]:
    """Host-reported build identity; every value is a string, never None."""
    env = os.environ if environment is None else environment
    commit = normalise_commit(_first_value(env, _COMMIT_ENV_VARS))
    return {
        "build_tag": (
            f"{RELEASE_NAME} {commit[:12]}" if commit else f"{RELEASE_NAME} unknown-commit"
        ),
        "commit": commit,
        "commit_short": commit[:12],
        "service": _first_value(env, _SERVICE_ENV_VARS),
        "branch": _first_value(env, _BRANCH_ENV_VARS),
    }


BUILD_TAG = build_identity()["build_tag"]
