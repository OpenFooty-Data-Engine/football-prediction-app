"""Offline tests for the read-only Neon TTL cache."""
from __future__ import annotations

import unittest

from openfooty_neon_cache import NeonReadCache, database_fingerprint


class _Clock:
    def __init__(self):
        self.value = 0.0

    def __call__(self):
        return self.value


class NeonReadCacheTests(unittest.TestCase):
    def test_cache_hit_avoids_second_query(self):
        calls = []
        cache = NeonReadCache(ttl_seconds=60)
        key = cache.key("postgresql://user:secret@example/db", "fixtures", {"limit": 10})

        first = cache.get_or_load(key, lambda: calls.append(1) or ["fixture"])
        second = cache.get_or_load(key, lambda: calls.append(2) or ["other"])

        self.assertEqual(first, ["fixture"])
        self.assertEqual(second, ["fixture"])
        self.assertEqual(calls, [1])

    def test_ttl_expiry_requeries(self):
        clock = _Clock()
        calls = []
        cache = NeonReadCache(ttl_seconds=5, clock=clock)
        key = cache.key("postgresql://example/db", "fixtures")
        cache.get_or_load(key, lambda: calls.append(1) or "first")
        clock.value = 6
        value = cache.get_or_load(key, lambda: calls.append(2) or "second")
        self.assertEqual(value, "second")
        self.assertEqual(calls, [1, 2])

    def test_failed_query_is_not_cached(self):
        cache = NeonReadCache()
        key = cache.key("postgresql://example/db", "fixtures")
        with self.assertRaises(RuntimeError):
            cache.get_or_load(key, lambda: (_ for _ in ()).throw(RuntimeError("down")))
        self.assertIsNone(cache.get(key))
        self.assertEqual(cache.get_or_load(key, lambda: "recovered"), "recovered")

    def test_none_result_is_cached(self):
        calls = []
        cache = NeonReadCache()
        key = cache.key("postgresql://example/db", "empty")
        self.assertIsNone(cache.get_or_load(key, lambda: calls.append(1) or None))
        self.assertIsNone(cache.get_or_load(key, lambda: calls.append(2) or None))
        self.assertEqual(calls, [1])

    def test_cache_key_contains_no_raw_secret(self):
        url = "postgresql://user:super-secret@example/db"
        key = NeonReadCache().key(url, "fixtures", {"limit": 10})
        self.assertNotIn("super-secret", repr(key))
        self.assertNotIn(url, repr(key))
        self.assertEqual(key[0], database_fingerprint(url))

    def test_refresh_clears_entries(self):
        cache = NeonReadCache()
        key = cache.key("postgresql://example/db", "fixtures")
        cache.get_or_load(key, lambda: "value")
        cache.clear()
        self.assertIsNone(cache.get(key))


if __name__ == "__main__":
    unittest.main()
