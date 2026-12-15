"""Shared PostgreSQL connection handling.

Every database caller uses this helper so that remote hosts require TLS and
transient connection failures are retried a bounded number of times. Retries
apply to connection establishment only; queries are never replayed here.
"""
from __future__ import annotations

import time
from urllib.parse import parse_qs, urlsplit

import psycopg

DEFAULT_ATTEMPTS = 3
DEFAULT_CONNECT_TIMEOUT = 10
RETRY_BASE_DELAY_SECONDS = 0.25
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", ""}


def _has_sslmode(database_url: str) -> bool:
    try:
        query = urlsplit(database_url).query
    except ValueError:
        return False
    return "sslmode" in parse_qs(query)


def _is_local(database_url: str) -> bool:
    try:
        host = (urlsplit(database_url).hostname or "").casefold()
    except ValueError:
        return False
    return host in LOCAL_HOSTS


def connection_options(
    database_url: str,
    *,
    read_only: bool = False,
    connect_timeout: int = DEFAULT_CONNECT_TIMEOUT,
) -> dict:
    options = {"connect_timeout": connect_timeout}
    if read_only:
        options["options"] = "-c default_transaction_read_only=on"
    if not _has_sslmode(database_url) and not _is_local(database_url):
        options["sslmode"] = "require"
    return options


def connect(
    database_url: str,
    *,
    read_only: bool = False,
    attempts: int = DEFAULT_ATTEMPTS,
    connect_timeout: int = DEFAULT_CONNECT_TIMEOUT,
    connector=None,
    sleep=time.sleep,
    extra_options: dict | None = None,
):
    """Open a connection, retrying transient failures with linear backoff."""
    if not str(database_url or "").strip():
        raise ValueError("DATABASE_URL is required.")
    open_connection = connector or psycopg.connect
    options = connection_options(
        database_url, read_only=read_only, connect_timeout=connect_timeout
    )
    if extra_options:
        options.update(extra_options)
    attempts = max(1, int(attempts))
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            return open_connection(database_url, **options)
        except psycopg.OperationalError as error:
            last_error = error
            if attempt == attempts:
                break
            sleep(RETRY_BASE_DELAY_SECONDS * attempt)
    assert last_error is not None
    raise last_error
