from __future__ import annotations

import hashlib
import unittest

from scripts.task_dedup.task_identity import (
    build_task_identity,
    canonical_json_bytes,
    compute_task_sha256,
    compute_task_key,
    normalize_task_text,
    task_key,
    validate_paths,
)


class TestTaskIdentity(unittest.TestCase):
    def test_normalize_task_text(self):
        self.assertEqual(normalize_task_text(" hello\\r\\nworld "), "hello\\nworld")
        self.assertEqual(normalize_task_text("\\r\\n foo \\r"), "foo")
        self.assertEqual(normalize_task_text("  hello\\r\\nworld  "), "hello\\nworld")
        self.assertEqual(normalize_task_text("\\r\\n  foo  \\r"), "foo")
        with self.assertRaises(TypeError):
            normalize_task_text(None)  # type: ignore[arg-type]

    def test_validate_paths(self):
        valid = ["scripts/foo.py", "bar/baz.py"]
        self.assertEqual(validate_paths(valid), valid)
        for invalid in ("", "/absolute/path.py", "path\\\\with\\\\backslash.py",
                        "./dot/segment.py", "a/../b.py", "a//b.py", "trailing/"):
            with self.assertRaises(ValueError):
                validate_paths([invalid])
        with self.assertRaises(ValueError):
            validate_paths(["dup.py", "dup.py"])
        with self.assertRaises(TypeError):
            validate_paths(None)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            validate_paths([None])  # type: ignore[list-item]

    def test_build_task_identity_determinism(self):
        paths_a = ["b.py", "a.py"]
        paths_b = ["a.py", "b.py"]
        id_a = build_task_identity("repo1", "main", "  task text\\r\\n ", paths_a)
        id_b = build_task_identity("repo1", "main", "task text", paths_b)
        self.assertEqual(id_a, id_b)
        self.assertEqual(id_a["paths"], ["a.py", "b.py"])
        self.assertEqual(compute_task_sha256(id_a), compute_task_sha256(id_b))

    def test_canonical_json_format(self):
        identity = build_task_identity("repo", "main", "task", ["z.py", "a.py"])
        b = canonical_json_bytes(identity)
        expected = b'{"base":"main","paths":["a.py","z.py"],"repo":"repo","schema_version":1,"task":"task"}'
        self.assertEqual(b, expected)

    def test_transient_exclusion(self):
        id1 = build_task_identity("repo", "main", "task", ["a.py"])
        id2 = build_task_identity("repo", "main", "task", ["a.py"])
        self.assertEqual(canonical_json_bytes(id1), canonical_json_bytes(id2))
        identity = id1
        serialized = canonical_json_bytes(identity)
        self.assertNotIn(b"run_id", serialized)
        self.assertNotIn(b"retry_count", serialized)
        self.assertNotIn(b"timestamp", serialized)

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            build_task_identity("", "main", "task", ["a.py"])
        with self.assertRaises(ValueError):
            build_task_identity("repo", " ", "task", ["a.py"])
        with self.assertRaises(ValueError):
            build_task_identity("repo", "main", "   ", ["a.py"])

    def test_deterministic_for_identical_inputs(self):
        args = ("org/repo", ["src/z.py", "src/a.py"], "  implement it\\r\\n carefully  ", "main")
        self.assertEqual(task_key(*args), task_key(*args))

    def test_target_path_order_does_not_change_payload_or_key(self):
        left = build_task_identity("org/repo", "main", "task", ["b.py", "a.py"])
        right = build_task_identity("org/repo", "main", "task", ["a.py", "b.py"])
        self.assertEqual(left, right)
        self.assertEqual(task_key("org/repo", ["b.py", "a.py"], "task", "main"),
                         task_key("org/repo", ["a.py", "b.py"], "task", "main"))

    def test_path_case_changes_key(self):
        self.assertNotEqual(task_key("repo", ["Src/a.py"], "task", "main"),
                            task_key("repo", ["src/a.py"], "task", "main"))

    def test_task_case_changes_key(self):
        self.assertNotEqual(task_key("repo", ["a.py"], "Fix Bug", "main"),
                            task_key("repo", ["a.py"], "fix Bug", "main"))

    def test_task_internal_whitespace_changes_key(self):
        self.assertNotEqual(task_key("repo", ["a.py"], "fix  bug", "main"),
                            task_key("repo", ["a.py"], "fix bug", "main"))
        self.assertNotEqual(task_key("repo", ["a.py"], "fix\\n bug", "main"),
                            task_key("repo", ["a.py"], "fix bug", "main"))

    def test_line_ending_variants_are_equivalent(self):
        self.assertEqual(normalize_task_text("first\\r\\nsecond\\rthird"),
                         "first\\nsecond\\nthird")
        self.assertEqual(task_key("repo", ["a.py"], " first\\r\\nsecond\\r ", "main"),
                         task_key("repo", ["a.py"], "first\\nsecond\\n", "main"))

    def test_each_identity_dimension_changes_key(self):
        baseline = task_key("repo", ["a.py"], "task", "main")
        self.assertNotEqual(baseline, task_key("other/repo", ["a.py"], "task", "main"))
        self.assertNotEqual(baseline, task_key("repo", ["a.py"], "task", "develop"))
        self.assertNotEqual(baseline, task_key("repo", ["b.py"], "task", "main"))
        self.assertNotEqual(baseline, task_key("repo", ["a.py"], "different task", "main"))

    def test_utf8_and_non_ascii_characters_are_preserved(self):
        payload = build_task_identity("org/équipe", "branche-é", "réparer naïve", ["données/équipe.py"])
        encoded = canonical_json_bytes(payload)
        self.assertIn("é".encode("utf-8"), encoded)
        self.assertNotIn(b"\\\\u00e9", encoded)
        self.assertEqual(task_key("org/équipe", ["données/équipe.py"], "réparer naïve", "branche-é"),
                         hashlib.sha256(encoded).hexdigest())

    def test_posix_valid_characters_are_preserved(self):
        self.assertEqual(validate_paths(["dir/file:name.py", "space in name.py"]),
                         ["dir/file:name.py", "space in name.py"])

    def test_repository_and_base_are_not_silently_normalized(self):
        payload = build_task_identity(" repo ", " main ", "task", ["a.py"])
        self.assertEqual(payload["repo"], " repo ")
        self.assertEqual(payload["base"], " main ")
        self.assertNotEqual(task_key("repo", ["a.py"], "task", "main"),
                            task_key(" repo ", ["a.py"], "task", " main "))

    def test_transient_values_are_not_part_of_api_or_payload(self):
        payload = build_task_identity("repo", "main", "task", ["a.py"])
        self.assertNotIn("run_id", payload)
        self.assertNotIn("retry_count", payload)
        self.assertNotIn("timestamp", payload)
        with self.assertRaises(TypeError):
            task_key("repo", ["a.py"], "task", "main", run_id="123")  # type: ignore[call-arg]

    def test_non_string_identifiers_are_rejected(self):
        with self.assertRaises(ValueError):
            task_key(None, ["a.py"], "task", "main")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            task_key("repo", ["a.py"], "task", None)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            task_key("repo", ["a.py"], None, "main")  # type: ignore[arg-type]

    def test_invalid_path_lists_and_values_are_rejected(self):
        for paths in (None, "a.py", ("a.py",)):
            with self.subTest(paths=paths), self.assertRaises(TypeError):
                validate_paths(paths)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            validate_paths([])
        with self.assertRaises(TypeError):
            validate_paths([None])  # type: ignore[list-item]

    def test_invalid_posix_paths_are_rejected(self):
        invalid_paths = (
            "", "/absolute/file.py", "//server/share.py", "a//b.py", "a/", "/",
            "./file.py", "a/./b.py", "../file.py", "a/../b.py", "a\\\\b.py",
            "\\\\server\\\\share.py", "a\\x00b.py",
        )
        for path in invalid_paths:
            with self.subTest(path=path), self.assertRaises(ValueError):
                validate_paths([path])

    def test_duplicate_paths_are_rejected(self):
        with self.assertRaises(ValueError):
            validate_paths(["src/a.py", "src/a.py"])

    def test_path_case_is_not_collapsed_for_duplicates(self):
        self.assertEqual(validate_paths(["Src/a.py", "src/a.py"]),
                         ["Src/a.py", "src/a.py"])


if __name__ == "__main__":
    unittest.main()
