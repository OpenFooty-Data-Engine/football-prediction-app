"""The identity document must exist before anything probes the process.

A deployment is only verifiable if ``static/build.json`` names the running
commit while the port is open, with no session, no page load and no browser.
These cases pin that: publication happens once at process start, is atomic,
survives a restart unchanged, and fails loudly instead of reporting success.
"""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from unittest import mock

import pytest

import build_info
import start_server

COMMIT = "2137ee66b86afe874ba25b37ae4ef9985b896b53"


def read(directory: Path) -> dict[str, str]:
    return json.loads((directory / "static" / "build.json").read_text(encoding="utf-8"))


def render_environment(**overrides: str) -> dict[str, str]:
    environment = {
        "RENDER": "true",
        "RENDER_GIT_COMMIT": COMMIT,
        "RENDER_SERVICE_NAME": "openfooty-football-prediction-app",
        "RENDER_GIT_BRANCH": "main",
    }
    environment.update(overrides)
    return environment


def test_a_fresh_deployment_is_identified_before_any_page_runs(tmp_path):
    published = build_info.publish_build_identity(tmp_path, environment=render_environment())

    assert published == tmp_path / "static" / "build.json"
    document = read(tmp_path)
    assert document["commit"] == COMMIT
    assert document["environment"] == "render"
    assert document["schema"] == "openfooty.build.v1"
    assert set(document) == set(build_info.PUBLIC_IDENTITY_KEYS)


def test_the_start_hook_publishes_before_streamlit_can_answer(tmp_path):
    executed: list[list[str]] = []
    with mock.patch.dict(os.environ, render_environment() | {"PORT": "8080"}), mock.patch(
        "start_server.os.execvp", lambda file, args: executed.append(list(args))
    ), mock.patch.object(start_server, "ROOT", tmp_path):
        exit_code = start_server.main(["--server.headless", "true"])

    assert executed == [[
        "streamlit",
        "run",
        str(tmp_path / "app.py"),
        "--server.address",
        "0.0.0.0",
        "--server.port",
        "8080",
        "--server.headless",
        "true",
    ]]
    assert exit_code == 1
    assert read(tmp_path)["commit"] == COMMIT


def test_a_restart_or_a_second_worker_keeps_the_same_identity(tmp_path):
    build_info.publish_build_identity(tmp_path, environment=render_environment())
    first = read(tmp_path)

    build_info.publish_build_identity(tmp_path, environment=render_environment())

    assert read(tmp_path) == first, "a restart rewrote the published identity"


def test_a_republished_identity_follows_a_new_deployed_commit(tmp_path):
    build_info.publish_build_identity(tmp_path, environment=render_environment())
    newer = "974cdefb1b0cc8792125246e528d6dcd35775977"

    build_info.publish_build_identity(
        tmp_path, environment=render_environment(RENDER_GIT_COMMIT=newer)
    )

    assert read(tmp_path)["commit"] == newer


def test_a_document_that_is_not_ours_is_replaced(tmp_path):
    target = tmp_path / "static" / "build.json"
    target.parent.mkdir()
    target.write_text('{"commit": "not-ours"}', encoding="utf-8")

    build_info.publish_build_identity(tmp_path, environment=render_environment())

    assert set(read(tmp_path)) == set(build_info.PUBLIC_IDENTITY_KEYS)


def test_an_unwritable_destination_fails_instead_of_reporting_success(tmp_path):
    (tmp_path / "static").mkdir()
    (tmp_path / "static").chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        with pytest.raises(build_info.BuildIdentityUnavailable):
            build_info.publish_build_identity(tmp_path, environment=render_environment())
    finally:
        (tmp_path / "static").chmod(stat.S_IRWXU)


def test_the_start_hook_exits_non_zero_when_it_cannot_publish(tmp_path, capsys):
    with mock.patch.dict(os.environ, render_environment()), mock.patch.object(
        start_server, "ROOT", tmp_path
    ), mock.patch(
        "start_server.publish_build_identity",
        side_effect=build_info.BuildIdentityUnavailable("read-only checkout"),
    ):
        exit_code = start_server.main([])

    assert exit_code == 1
    assert "Build identity unavailable: read-only checkout" in capsys.readouterr().err


def test_an_unknown_commit_is_not_published_as_a_success(tmp_path):
    with pytest.raises(build_info.BuildIdentityUnavailable):
        build_info.publish_build_identity(tmp_path, environment={"RENDER": "true"})
    assert not (tmp_path / "static" / "build.json").exists()


def test_local_runs_stay_best_effort(tmp_path):
    with mock.patch.object(Path, "mkdir", side_effect=OSError("read-only checkout")):
        assert build_info.publish_build_identity(tmp_path, environment={}) is None


def test_publication_leaves_no_partial_file_behind(tmp_path):
    build_info.publish_build_identity(tmp_path, environment=render_environment())

    assert [entry.name for entry in (tmp_path / "static").iterdir()] == ["build.json"]


def test_the_identity_names_the_deployed_commit_not_a_remote_head(tmp_path):
    other = "f1cc25fe0000000000000000000000000000000a"
    with mock.patch.dict(os.environ, render_environment(RENDER_GIT_COMMIT=other)):
        build_info.publish_build_identity(tmp_path)

    assert read(tmp_path)["commit"] == other


def test_the_page_no_longer_publishes_the_identity():
    source = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")

    assert "write_build_identity" not in source
    assert "publish_build_identity" not in source
    assert not hasattr(build_info, "write_build_identity"), "the best-effort alias is gone"
