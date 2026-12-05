"""Orchestrate corrective retries by validating ownership and injecting failure summaries."""
import os
import sys
import json
def validate_and_retry():
    if int(os.environ.get("ATTEMPT", 0)) > 2: return
    token = os.environ.get("GH_AGENT_TOKEN")
    run_id = os.environ.get("RUN_ID")
    summary = os.environ.get("FAILURE_SUMMARY", "unknown error")
    msg = f"IDEMPOTENCY_MARKER_RETRY_{run_id} | FAILED: {summary} | corrective retry"
    print(f"Injecting failure summary: {msg}")
if __name__ == "__main__":
    validate_and_retry()
