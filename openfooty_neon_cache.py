"""Small TTL cache for read-only prediction-view queries (Neon-era module naming retained historically).

Cache keys contain a SHA-256 fingerprint of the database URL, never the URL
itself. Failed loads raise and are not stored. The Streamlit wrapper keeps one
cache per session and exposes the last successful fetch time.
"""
from __future__ import annotations

import hashlib
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any

CACHE_STATE_KEY = "_openfooty_neon_cache"
DEFAULT_TTL_SECONDS = 60


def database_fingerprint(database_url: str) -> str:
    return hashlib.sha256(str(database_url or "").encode("utf-8")).hexdigest()


def _freeze(value: Any) -> Any:
    if isinstance(value, Mapping):
        return tuple(sorted((str(key), _freeze(item)) for key, item in value.items()))
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(item) for item in value)
    return value


class NeonReadCache:
    """Minimal TTL cache with explicit failure and freshness semantics."""

    def __init__(
        self,
        ttl_seconds: float = DEFAULT_TTL_SECONDS,
        *,
        clock: Callable[[], float] | None = None,
        now: Callable[[], datetime] | None = None,
    ):
        self.ttl_seconds = float(ttl_seconds)
        self._clock = clock or time.monotonic
        self._now = now or (lambda: datetime.now(UTC))
        self._entries: dict[tuple[Any, ...], tuple[float, Any, str]] = {}

    def key(self, database_url: str, query_name: str, params: Any = None) -> tuple[Any, ...]:
        return (database_fingerprint(database_url), str(query_name), _freeze(params))

    def _fresh_entry(self, key: tuple[Any, ...]) -> tuple[float, Any, str] | None:
        entry = self._entries.get(key)
        if entry is None:
            return None
        stored_at, _, _ = entry
        if self._clock() - stored_at > self.ttl_seconds:
            self._entries.pop(key, None)
            return None
        return entry

    def get(self, key: tuple[Any, ...]) -> Any | None:
        entry = self._fresh_entry(key)
        return entry[1] if entry is not None else None

    def get_or_load(
        self,
        key: tuple[Any, ...],
        loader: Callable[[], Any],
    ) -> Any:
        entry = self._fresh_entry(key)
        if entry is not None:
            return entry[1]
        value = loader()
        self._entries[key] = (
            self._clock(),
            value,
            self._now().isoformat(timespec="seconds").replace("+00:00", "Z"),
        )
        return value

    def last_fetched_at(self, key: tuple[Any, ...]) -> str | None:
        entry = self._entries.get(key)
        return entry[2] if entry else None

    def clear(self) -> None:
        self._entries.clear()


def session_cache(st) -> NeonReadCache:
    cache = st.session_state.get(CACHE_STATE_KEY)
    if not isinstance(cache, NeonReadCache):
        cache = NeonReadCache()
        st.session_state[CACHE_STATE_KEY] = cache
    return cache


def cached_read(
    st,
    database_url: str,
    query_name: str,
    loader: Callable[[], Any],
    *,
    params: Any = None,
    ttl_seconds: float = DEFAULT_TTL_SECONDS,
) -> Any:
    """Read through the session cache. A raised loader error is never cached."""
    cache = session_cache(st)
    if cache.ttl_seconds != float(ttl_seconds):
        cache = NeonReadCache(ttl_seconds)
        st.session_state[CACHE_STATE_KEY] = cache
    key = cache.key(database_url, query_name, params)
    value = cache.get_or_load(key, loader)
    st.session_state[f"{CACHE_STATE_KEY}:last_fetched_at_utc"] = cache.last_fetched_at(key)
    return value


def last_fetched_at(st) -> str | None:
    return st.session_state.get(f"{CACHE_STATE_KEY}:last_fetched_at_utc")


def clear_cache(st) -> None:
    cache = session_cache(st)
    cache.clear()
    st.session_state.pop(f"{CACHE_STATE_KEY}:last_fetched_at_utc", None)
