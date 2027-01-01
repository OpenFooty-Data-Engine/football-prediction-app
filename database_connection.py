"""Shared PostgreSQL connection handling.

Every database caller uses this helper so that remote hosts require TLS and
transient connection failures are retried a bounded number of times. Retries
apply to connection establishment only; queries are never replayed here.
"""
from __future__ import annotations

import os
import re
import sys
import time
from urllib.parse import parse_qs, urlsplit

import psycopg

DEFAULT_ATTEMPTS = 3
DEFAULT_CONNECT_TIMEOUT = 10
RETRY_BASE_DELAY_SECONDS = 0.25
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", ""}


READONLY_DATABASE_URL_ENV = "OPENFOOTY_APP_READONLY_DATABASE_URL"
PREDICTION_DATABASE_URL_ENV = "OPENFOOTY_PREDICTION_DATABASE_URL"


def _url_user(database_url: str) -> str:
    """The username embedded in a URL or keyword DSN; empty when unknown."""
    if _is_url(database_url):
        try:
            return (urlsplit(database_url).username or "").casefold()
        except ValueError:
            return ""
    match = re.search(r"(?:^|\s)user\s*=\s*'?([^'\s]+)", database_url)
    return match.group(1).casefold() if match else ""


def warn_on_obvious_superuser(database_url: str, *, stderr=None) -> str:
    """Emit a loud operator warning when a connection points at superuser.

    Phase 2 (WS1) removes the application's reliance on the Layerbase
    "postgres" superuser: the app must use the dedicated read-only login
    (openfooty_app_runtime). This guard makes a misconfiguration visible on
    startup without changing behaviour; the URL is still returned untouched
    (hosts without the dedicated role yet may legitimately stage on owner
    credentials until the operator applies the role package).
    """
    if _url_user(database_url) == "postgres":
        (stderr or sys.stderr).write(
            "WARNING: this connection uses the postgres superuser account. "
            "Phase 2 requires the dedicated openfooty_app_runtime read-only "
            "login (scripts/security/roles.sql in the engine repo); until it "
            "is provisioned, keep read-only mode enforced by the connection "
            "pool.\n"
        )
    return database_url


def environment_database_url() -> str:
    """The read-only URL a container host injected as an environment variable.

    Streamlit Community Cloud supplies configuration through ``st.secrets``,
    which reads ``.streamlit/secrets.toml``; a container host such as Render
    supplies the same values as environment variables, which ``st.secrets``
    never sees. Without this, a correctly configured container runs with the
    picker disabled.

    Only the explicit read-only name is honoured. A platform-injected
    ``DATABASE_URL`` is deliberately ignored: hosts set it automatically for an
    attached database, and that credential is usually the writable owner, which
    would break the read-only contract the pages advertise.
    """
    return str(os.environ.get(READONLY_DATABASE_URL_ENV) or "").strip()


def readonly_database_url(secrets=None) -> str:
    """The canonical read-only URL: environment first, then Streamlit secrets.

    A container host supplies environment variables, which ``st.secrets`` never
    sees; a Streamlit host supplies secrets. Both name the same read-only role,
    so the two lookups live here instead of being repeated per page.
    """
    injected = warn_on_obvious_superuser(environment_database_url())
    if injected:
        return injected
    if secrets is None:
        return ""
    try:
        return str(secrets.get(READONLY_DATABASE_URL_ENV, "") or "").strip()
    except Exception:  # noqa: BLE001 - Streamlit secrets may raise any error
        return ""


def environment_prediction_database_url() -> str:
    """The dedicated Prediction Lab database URL supplied by the host.

    This is deliberately separate from the canonical OpenFooty read-only
    connection. A Render-injected DATABASE_URL is not trusted as the
    prediction store because it may belong to an unrelated attached database.
    """
    return str(os.environ.get(PREDICTION_DATABASE_URL_ENV) or "").strip()


def _is_url(database_url: str) -> bool:
    return "://" in database_url


def _has_sslmode(database_url: str) -> bool:
    if not _is_url(database_url):
        return bool(re.search(r"(?:^|\s)sslmode\s*=", database_url))
    try:
        query = urlsplit(database_url).query
    except ValueError:
        return False
    return "sslmode" in parse_qs(query)


def _dsn_host(database_url: str) -> str:
    """Host of a URL or libpq keyword DSN; empty when it cannot be determined."""
    if _is_url(database_url):
        try:
            return (urlsplit(database_url).hostname or "").casefold()
        except ValueError:
            return ""
    match = re.search(r"(?:^|\s)host\s*=\s*'?([^'\s]+)", database_url)
    return match.group(1).casefold() if match else ""


def _is_local(database_url: str) -> bool:
    host = _dsn_host(database_url)
    if host:
        return host in LOCAL_HOSTS
    # A URL without a host uses a unix socket, which is local. A keyword DSN
    # without host= falls back to PGHOST, so treat it as remote to keep TLS on.
    return _is_url(database_url)


def connection_options(
    database_url: str,
    *,
    connect_timeout: int = DEFAULT_CONNECT_TIMEOUT,
) -> dict:
    # Pooled Neon (PgBouncer) rejects session settings sent as startup options.
    # Read-only mode is applied to the returned connection instead.
    options = {"connect_timeout": connect_timeout}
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
    options = connection_options(database_url, connect_timeout=connect_timeout)
    if extra_options:
        options.update(extra_options)
    attempts = max(1, int(attempts))
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            connection = open_connection(database_url, **options)
            if read_only:
                connection.read_only = True
            return connection
        except psycopg.OperationalError as error:
            last_error = error
            if attempt == attempts:
                break
            sleep(RETRY_BASE_DELAY_SECONDS * attempt)
    assert last_error is not None
    raise last_error
def pooled_connect(
    database_url: str,
    *,
    read_only: bool = True,
    connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
    statement_timeout: str = "10s",
    wake_window: float = 45.0,
    pool_max: int = 4,
    backoff_base: float = RETRY_BASE_DELAY_SECONDS,
    backoff_cap: float = 6.0,
    **overrides,
):
    """A lazily acquired connection from the shared hibernation-resilient pool.

    ``database_session`` serialises wake attempts per target (single-flight),
    retries transient failures with exponential backoff and jitter, applies
    connect/statement timeouts, recreates stale connections, and bounds
    concurrent connections per target so a burst of page loads can never blow
    past Layerbase's 20-connection budget. No keep-alive is performed; the
    database is left to hibernate when idle.

    Use as ``with pooled_connect(url) as connection:``. The default target pool
    holds at most ``pool_max`` connections and reuses them across calls.
    """
    from database_session import acquire_database

    return acquire_database(
        database_url,
        read_only=read_only,
        connect_timeout=connect_timeout,
        statement_timeout=statement_timeout,
        wake_window=wake_window,
        pool_max=pool_max,
        backoff_base=backoff_base,
        backoff_cap=backoff_cap,
        **overrides,
    )


def pooled_probe(database_url: str, *, probe_sql: str = "SELECT 1", **pool_overrides):
    """Reachability probe for a database target through its shared pool.

    Returns a ``database_session.DatabaseState`` (connected/unavailable) and
    never exposes credentials. Callers decide "empty" from their own row-count
    queries; this only distinguishes reachable from unreachable.
    """
    from database_session import DatabasePool, probe_database

    pool = DatabasePool(database_url, **pool_overrides)
    return probe_database(pool, probe_sql=probe_sql)