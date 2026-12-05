from __future__ import annotations

import hashlib
import unittest

from scripts.task_dedup.task_identity import (
    build_task_identity,
    canonical_json_bytes,
    compute_task_key,
    normalize_task_text,
    task_key,
    validate_target_paths,
)


class TestTaskIdentity(unittest.TestCase):
    def test_deterministic_for_identical_inputs(self) -> None:
        args = ("org/repo", ["src/z.py", "src/a.py"], "  implement it\r\n carefully  ", "main")
        self.assertEqual(task_key(*args), task_key(*args))

    def test_target_path_order_does_not_change_payload_or_key(self) -> None:
        left = build_task_identity("org/repo", ["b.py", "a.py"], "task", "main")
        right = build_task_identity("org/repo", ["a.py", "b.py"], "task", "main")
        self.assertEqual(left, right)
        self.assertEqual(task_key("org/repo", ["b.py", "a.py"], "task", "main"),
                         task_key("org/repo", ["a.py", "b.py"], "task", "main"))

    def test_path_case_changes_key(self) -> None:
        self.assertNotEqual(task_key("repo", ["Src/a.py"], "task", "main"),
                            task_key("repo", ["src/a.py"], "task", "main"))

    def test_task_case_changes_key(self) -> None:
        self.assertNotEqual(task_key("repo", ["a.py"], "Fix Bug", "main"),
                            task_key("repo", ["a.py"], "fix Bug", "main"))

    def test_task_internal_whitespace_changes_key(self) -> None:
        self.assertNotEqual(task_key("repo", ["a.py"], "fix  bug", "main"),
                            task_key("repo", ["a.py"], "fix bug", "main"))
        self.assertNotEqual(task_key("repo", ["a.py"], "fix\n bug", "main"),
                            task_key("repo", ["a.py"], "fix bug", "main"))

    def test_line_ending_variants_are_equivalent(self) -> None:
        self.assertEqual(normalize_task_text("first\r\nsecond\rthird"),
                         "first\nsecond\nthird")
        self.assertEqual(task_key("repo", ["a.py"], " first\r\nsecond\r ", "main"),
                         task_key("repo", ["a.py"], "first\nsecond\n", "main"))

    def test_each_identity_dimension_changes_key(self) -> None:
        baseline = task_key("repo", ["a.py"], "task", "main")
        self.assertNotEqual(baseline, task_key("other/repo", ["a.py"], "task", "main"))
        self.assertNotEqual(baseline, task_key("repo", ["a.py"], "task", "develop"))
        self.assertNotEqual(baseline, task_key("repo", ["b.py"], "task", "main"))
        self.assertNotEqual(baseline, task_key("repo", ["a.py"], "different task", "main"))

    def test_payload_schema_and_canonical_json(self) -> None:
        payload = build_task_identity("repo", ["z.py", "a.py"], "task", "main")
        self.assertEqual(
            payload,
            {
                "schema_version": 1,
                "repository": "repo",
                "target_paths": ["a.py", "z.py"],
                "task_text": "task",
                "base_branch": "main",
            },
        )
        expected = (
            b'{"base_branch":"main","repository":"repo","schema_version":1,'
            b'"target_paths":["a.py","z.py"],"task_text":"task"}'
        )
        self.assertEqual(canonical_json_bytes(payload), expected)
        self.assertEqual(task_key("repo", ["z.py", "a.py"], "task", "main"),
                         hashlib.sha256(expected).hexdigest())

    def test_utf8_and_non_ascii_characters_are_preserved(self) -> None:
        payload = build_task_identity("org/équipe", ["données/équipe.py"], "réparer naïve", "branche-é")
        encoded = canonical_json_bytes(payload)
        self.assertIn("é".encode("utf-8"), encoded)
        self.assertNotIn(b"\\u00e9", encoded)
        self.assertEqual(task_key("org/équipe", ["données/équipe.py"], "réparer naïve", "branche-é"),
                         hashlib.sha256(encoded).hexdigest())

    def test_posix_valid_characters_are_preserved(self) -> None:
        self.assertEqual(validate_target_paths(["dir/file:name.py", "space in name.py"]),
                         ["dir/file:name.py", "space in name.py"])

    def test_repository_and_base_are_not_silently_normalized(self) -> None:
        payload = build_task_identity(" repo ", ["a.py"], "task", " main ")
        self.assertEqual(payload["repository"], " repo ")
        self.assertEqual(payload["base_branch"], " main ")
        self.assertNotEqual(task_key("repo", ["a.py"], "task", "main"),
                            task_key(" repo ", ["a.py"], "task", " main "))

    def test_transient_values_are_not_part_of_api_or_payload(self) -> None:
        payload = build_task_identity("repo", ["a.py"], "task", "main")
        self.assertNotIn("run_id", payload)
        self.assertNotIn("retry_count", payload)
        self.assertNotIn("timestamp", payload)
        with self.assertRaises(TypeError):
            task_key("repo", ["a.py"], "task", "main", run_id="123")  # type: ignore[call-arg]

    def test_blank_repository_base_and_task_are_rejected(self) -> None:
        for repository in ("", " ", "\t"):
            with self.subTest(repository=repository), self.assertRaises(ValueError):
                task_key(repository, ["a.py"], "task", "main")
        for base_branch in ("", " ", "\n"):
            with self.subTest(base_branch=base_branch), self.assertRaises(ValueError):
                task_key("repo", ["a.py"], "task", base_branch)
        for task_text in ("", " ", "\r\n \t"):
            with self.subTest(task_text=task_text), self.assertRaises(ValueError):
                task_key("repo", ["a.py"], task_text, "main")

    def test_non_string_identifiers_are_rejected(self) -> None:
        with self.assertRaises(ValueError):
            task_key(None, ["a.py"], "task", "main")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            task_key("repo", ["a.py"], "task", None)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            task_key("repo", ["a.py"], None, "main")  # type: ignore[arg-type]

    def test_invalid_path_lists_and_values_are_rejected(self) -> None:
        for paths in (None, "a.py", ( "a.py", )):
            with self.subTest(paths=paths), self.assertRaises(TypeError):
                validate_target_paths(paths)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            validate_target_paths([])
        with self.assertRaises(TypeError):
            validate_target_paths([None])  # type: ignore[list-item]

    def test_invalid_posix_paths_are_rejected(self) -> None:
        invalid_paths = (
            "",
            "/absolute/file.py",
            "//server/share.py",
            "a//b.py",
            "a/",
            "/",
            "./file.py",
            "a/./b.py",
            "../file.py",
            "a/../b.py",
            "a\\b.py",
            "\\\\server\\share.py",
            "a\x00b.py",
        )
        for path in invalid_paths:
            with self.subTest(path=path), self.assertRaises(ValueError):
                validate_target_paths([path])

    def test_duplicate_paths_are_rejected(self) -> None:
        with self.assertRaises(ValueError):
            validate_target_paths(["src/a.py", "src/a.py"])

    def test_path_case_is_not_collapsed_for_duplicates(self) -> None:
        self.assertEqual(validate_target_paths(["Src/a.py", "src/a.py"]),
                         ["Src/a.py", "src/a.py"])


    # Preserve the prior suite's named regression signals while adapting them
    # to the version-1 validated task-key API.
    def test_normalize_task_text(self) -> None:
        self.assertEqual(normalize_task_text("  hello\\r\\nworld  "), "hello\\nworld")
        self.assertEqual(normalize_task_text("\\r\\n  foo  \\r"), "foo")
        with self.assertRaises(TypeError):
            normalize_task_text(None)  # type: ignore[arg-type]

    def test_validate_paths(self) -> None:
        valid = ["scripts/foo.py", "bar/baz.py"]
        self.assertEqual(validate_target_paths(valid), valid)
        for invalid in ("", "/absolute/path.py", "path\\\\with\\\\backslash.py",
                        "./dot/segment.py", "a/../b.py", "a//b.py", "trailing/"):
            with self.assertRaises(ValueError):
                validate_target_paths([invalid])
        with self.assertRaises(ValueError):
            validate_target_paths(["dup.py", "dup.py"])
        with self.assertRaises(TypeError):
            validate_target_paths(None)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            validate_target_paths([None])  # type: ignore[list-item]

    def test_build_task_identity_determinism(self) -> None:
        paths_a = ["b.py", "a.py"]
        paths_b = ["a.py", "b.py"]
        identity_a = build_task_identity("repo1", paths_a, "  task text\\r\\n ", "main")
        identity_b = build_task_identity("repo1", paths_b, "task text", "main")
        self.assertEqual(identity_a, identity_b)
        self.assertEqual(identity_a["target_paths"], ["a.py", "b.py"])
        self.assertEqual(task_key("repo1", paths_a, "task text", "main"),
                         task_key("repo1", paths_b, "task text", "main"))

    def test_canonical_json_format(self) -> None:
        identity = build_task_identity("repo", ["z.py", "a.py"], "task", "main")
        expected = (
            b'{"base_branch":"main","repository":"repo","schema_version":1,'
            b'"target_paths":["a.py","z.py"],"task_text":"task"}'
        )
        self.assertEqual(canonical_json_bytes(identity), expected)

    def test_transient_exclusion(self) -> None:
        identity = build_task_identity("repo", ["a.py"], "task", "main")
        serialized = canonical_json_bytes(identity)
        self.assertNotIn(b"run_id", serialized)
        self.assertNotIn(b"retry_count", serialized)
        self.assertNotIn(b"timestamp", serialized)

    def test_invalid_inputs(self) -> None:
        with self.assertRaises(ValueError):
            build_task_identity("", ["a.py"], "task", "main")
        with self.assertRaises(ValueError):
            build_task_identity("repo", ["a.py"], "task", " ")
        with self.assertRaises(ValueError):
            build_task_identity("repo", ["a.py"], "   ", "main")


if __name__ == "__main__":
    unittest.main()
