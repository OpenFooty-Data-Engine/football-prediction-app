from __future__ import annotations

import unittest
from scripts.task_dedup.task_identity import (
    normalize_task_text,
    validate_paths,
    build_task_identity,
    canonical_json_bytes,
    compute_task_sha256,
)


class TestTaskIdentity(unittest.TestCase):

    def test_normalize_task_text(self):
        self.assertEqual(normalize_task_text("  hello\r\nworld  "), "hello\nworld")
        self.assertEqual(normalize_task_text("\r\n  foo  \r"), "foo")
        with self.assertRaises(TypeError):
            normalize_task_text(None) # type: ignore

    def test_validate_paths(self):
        valid = ["scripts/foo.py", "bar/baz.py"]
        self.assertEqual(validate_paths(valid), valid)
        with self.assertRaises(ValueError):
            validate_paths([""])
        with self.assertRaises(ValueError):
            validate_paths(["/absolute/path.py"])
        with self.assertRaises(ValueError):
            validate_paths(["path\\with\\backslash.py"])
        with self.assertRaises(ValueError):
            validate_paths(["./dot/segment.py"])
        with self.assertRaises(ValueError):
            validate_paths(["a/../b.py"])
        with self.assertRaises(ValueError):
            validate_paths(["dup.py", "dup.py"])
        with self.assertRaises(TypeError):
            validate_paths(None) # type: ignore
        with self.assertRaises(TypeError):
            validate_paths([None]) # type: ignore

    def test_build_task_identity_determinism(self):
        paths_a = ["b.py", "a.py"]
        paths_b = ["a.py", "b.py"]
        id_a = build_task_identity("repo1", "main", "  task text\r\n ", paths_a)
        id_b = build_task_identity("repo1", "main", "task text", paths_b)
        self.assertEqual(id_a, id_b)
        self.assertEqual(id_a["paths"], ["a.py", "b.py"])
        self.assertEqual(compute_task_sha256(id_a), compute_task_sha256(id_b))

    def test_canonical_json_format(self):
        identity = build_task_identity("repo", "main", "task", ["z.py", "a.py"])
        b = canonical_json_bytes(identity)
        expected = b'{"base":"main","paths":["a.py","z.py"],"repo":"repo","task":"task","version":1}'
        self.assertEqual(b, expected)

    def test_transient_exclusion(self):
        id1 = build_task_identity("repo", "main", "task", ["a.py"], _run_id="123", _retry_count=1, _timestamp="now")
        id2 = build_task_identity("repo", "main", "task", ["a.py"], _run_id="999", _retry_count=5, _timestamp="later")
        self.assertEqual(canonical_json_bytes(id1), canonical_json_bytes(id2))

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            build_task_identity("", "main", "task", ["a.py"])
        with self.assertRaises(ValueError):
            build_task_identity("repo", " ", "task", ["a.py"])
        with self.assertRaises(ValueError):
            build_task_identity("repo", "main", "   ", ["a.py"])


if __name__ == "__main__":
    unittest.main()
