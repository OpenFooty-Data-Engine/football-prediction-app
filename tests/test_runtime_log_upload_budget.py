"""The runtime-log forwarder must not post the same failure forever.

Streamlit logs an uncaught script exception on every rerun, so an unguarded
forwarder turned one broken widget into an unbounded stream of GitHub API
writes, each holding the script thread for the HTTP timeout. A real failure
raised on every rerun is exactly the state a crashing app is in.
"""
from __future__ import annotations

import logging
import sys
import unittest
from unittest import mock

import app


class RuntimeLogUploadBudgetTests(unittest.TestCase):
    def setUp(self):
        self.uploads: list[str] = []
        patcher = mock.patch.object(
            app, "_upload_startup_failure", side_effect=self._record_upload
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        self.handler = app._GitHubRuntimeLogHandler()

    def _record_upload(self, text, event_name="streamlit_application_error"):
        self.uploads.append(text)
        return ("", "")

    def _record(self, message: str = "boom", level: int = logging.ERROR, name="streamlit"):
        try:
            raise ValueError(message)
        except ValueError:
            exc_info = sys.exc_info()
        return logging.LogRecord(name, level, __file__, 1, message, None, exc_info)

    def test_the_same_traceback_is_uploaded_once(self):
        record = self._record()

        for _ in range(6):
            self.handler.emit(record)

        self.assertEqual(len(self.uploads), 1)

    def test_distinct_tracebacks_are_bounded_by_the_budget(self):
        for index in range(self.handler.max_uploads + 4):
            self.handler.emit(self._record(f"failure {index}"))

        self.assertEqual(len(self.uploads), self.handler.max_uploads)

    def test_a_failed_upload_still_spends_its_slot(self):
        with mock.patch.object(
            app, "_upload_startup_failure", side_effect=RuntimeError("network down")
        ):
            record = self._record()
            self.handler.emit(record)
            self.handler.emit(record)

        self.assertEqual(self.handler._uploaded.__len__(), 1)

    def test_only_error_level_exception_records_are_forwarded(self):
        self.handler.emit(self._record("warning", level=logging.WARNING))

        self.assertEqual(self.uploads, [])

    def test_importing_the_app_attaches_one_forwarder(self):
        streamlit_logger = logging.getLogger("streamlit")
        markers = [
            handler
            for handler in streamlit_logger.handlers
            if getattr(handler, "_football_github_runtime_handler", False)
        ]

        self.assertEqual(len(markers), 1)


if __name__ == "__main__":
    unittest.main()
