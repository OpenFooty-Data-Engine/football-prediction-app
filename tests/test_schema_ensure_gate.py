"""The create-if-needed gate keeps DDL off the hot path and keeps URLs out of memory."""
from __future__ import annotations

import unittest

from schema_migrations import (
    forget_ensured_schemas,
    mark_schema_ensured,
    schema_already_ensured,
    schema_ensure_key,
)

URL = "postgresql://app:secret@db.example.com:5432/football"


class SchemaEnsureGateTests(unittest.TestCase):
    def setUp(self):
        forget_ensured_schemas()

    def tearDown(self):
        forget_ensured_schemas()

    def test_a_target_is_ensured_only_after_it_is_marked(self):
        self.assertFalse(schema_already_ensured(URL))

        mark_schema_ensured(URL)

        self.assertTrue(schema_already_ensured(URL))
        self.assertFalse(schema_already_ensured("postgresql://other/db"))

    def test_the_key_is_a_fingerprint_that_does_not_leak_the_url(self):
        key = schema_ensure_key(URL)

        self.assertEqual(len(key), 64)
        self.assertNotIn("secret", key)
        self.assertNotIn("db.example.com", key)

    def test_forgetting_clears_every_target(self):
        mark_schema_ensured(URL)

        forget_ensured_schemas()

        self.assertFalse(schema_already_ensured(URL))


if __name__ == "__main__":
    unittest.main()
