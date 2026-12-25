"""Single source for the deployment build identity.

The Streamlit caption and the readiness heartbeat report the same values, so the
deployment probe can tie a heartbeat to the commit that produced it. The commit
is read from the host, never hand-maintained: a build tag edited by hand goes
stale the moment the next commit lands, and then the heartbeat names a build
that is no longer deployed.
"""
from __future__ import annotations

import json
import os
import platform
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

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

BUILD_IDENTITY_SCHEMA = "openfooty.build.v1"
BUILD_IDENTITY_FILE = Path("static") / "build.json"


def build_identity_document(environment: Mapping[str, str] | None = None) -> dict[str, str]:
    """The public build document: identity only, never configuration.

    The deployment verifier has to learn which commit is running. A health
    endpoint answers liveness, a readiness heartbeat needs a write token, so the
    running commit is published as a static file instead: it is read-only, it
    contains no credential, and serving a file cannot execute anything.
    """
    env = os.environ if environment is None else environment
    identity = build_identity(env)
    return {
        "schema": BUILD_IDENTITY_SCHEMA,
        "application": "football-prediction-app",
        "release": RELEASE_NAME,
        "commit": identity["commit"],
        "built_at_utc": datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "environment": "render" if env.get("RENDER") or env.get("RENDER_GIT_COMMIT") else "local",
        "python": platform.python_version(),
    }


PUBLIC_IDENTITY_KEYS = frozenset(build_identity_document({}))


class BuildIdentityUnavailable(RuntimeError):
    """The running commit could not be published where the verifier reads it."""


def read_build_identity(directory: Path | str | None = None) -> dict[str, str] | None:
    """The published document, or None when it is absent or not one we wrote."""
    target = Path(directory) / BUILD_IDENTITY_FILE if directory else BUILD_IDENTITY_FILE
    try:
        document = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(document, dict) or set(document) != PUBLIC_IDENTITY_KEYS:
        return None
    if not all(isinstance(value, str) for value in document.values()):
        return None
    return document


def publish_build_identity(
    directory: Path | str | None = None,
    *,
    environment: Mapping[str, str] | None = None,
    require: bool | None = None,
) -> Path | None:
    """Publish the document once, before anything can probe the process.

    A document that already names the running commit is left untouched, so a
    restart or a second worker cannot move the build time or race the writer.
    On a host that must be verifiable, an unwritable destination or an unknown
    commit raises instead of reporting a deployment as successful.
    """
    env = os.environ if environment is None else environment
    desired = build_identity_document(env)
    if require is None:
        require = desired["environment"] == "render"
    target = Path(directory) / BUILD_IDENTITY_FILE if directory else BUILD_IDENTITY_FILE
    existing = read_build_identity(target.parent)
    if existing is not None and desired["commit"] and existing["commit"] == desired["commit"]:
        return target
    if require and not desired["commit"]:
        raise BuildIdentityUnavailable(
            "the host reports no deployed commit, so the running build cannot be identified"
        )
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(".json.tmp")
        with temporary.open("w", encoding="utf-8") as handle:
            handle.write(json.dumps(desired, sort_keys=True))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
    except OSError as exc:
        if require:
            raise BuildIdentityUnavailable(str(exc)) from exc
        return None
    return target

