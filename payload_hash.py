"""One canonical JSON encoding, so equal payloads hash equally everywhere.

Mapping files, evidence payloads and settlement records all carry a
``*_sha256`` field. Each module used to spell the encoding out for itself, and
a single difference in separators or key order between two copies would make
the same payload hash differently depending on which module wrote it.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any


def canonical_json(value: Any) -> str:
    """Compact, key-sorted JSON that preserves non-ASCII text."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def canonical_sha256(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()
