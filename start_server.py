"""Start the server: publish the build identity, then hand over to Streamlit.

Streamlit serves ``static/`` from this checkout, but the release verifier reads
``/app/static/build.json`` as soon as the port answers. Writing the document
here, once and before the server starts, keeps a fresh deployment identifiable
without anyone opening the app in a browser, and keeps it out of page rendering,
which used to publish it only after a session had run. A process that cannot
publish its identity exits instead of serving a release nobody can identify.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from build_info import BuildIdentityUnavailable, publish_build_identity

ROOT = Path(__file__).resolve().parent


def main(argv: list[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    try:
        publish_build_identity(ROOT)
    except BuildIdentityUnavailable as exc:
        print(f"Build identity unavailable: {exc}", file=sys.stderr)
        return 1
    command = [
        "streamlit",
        "run",
        str(ROOT / "app.py"),
        "--server.address",
        os.environ.get("SERVER_ADDRESS", "0.0.0.0"),
        "--server.port",
        os.environ.get("PORT", "8501"),
        *arguments,
    ]
    try:
        os.execvp(command[0], command)
    except OSError as exc:
        print(f"Cannot start Streamlit: {exc}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
