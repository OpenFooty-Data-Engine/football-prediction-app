"""Cumulative pagination for card lists.

The fixture page used to slice the first 24 cards and stop, so anything beyond
the first page was reachable only through the dense table. "Load more" keeps the
cards readable on a phone while letting a reader reach every matching fixture.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import TypeVar

PAGE_SIZE = 12
T = TypeVar("T")


def page_count(total: int, page_size: int = PAGE_SIZE) -> int:
    """Whole pages needed for ``total`` rows; zero rows need none."""
    if page_size < 1:
        raise ValueError("page_size must be at least 1")
    return (max(0, int(total)) + page_size - 1) // page_size


def visible_count(page: int, total: int, page_size: int = PAGE_SIZE) -> int:
    """How many rows to show at ``page`` (0-based, cumulative)."""
    if page_size < 1:
        raise ValueError("page_size must be at least 1")
    return min(max(0, int(total)), (max(0, int(page)) + 1) * page_size)


def page_rows(rows: Sequence[T], page: int, page_size: int = PAGE_SIZE) -> list[T]:
    return list(rows)[: visible_count(page, len(rows), page_size)]


def remaining(page: int, total: int, page_size: int = PAGE_SIZE) -> int:
    return max(0, int(total) - visible_count(page, total, page_size))


def next_page(page: int, total: int, page_size: int = PAGE_SIZE) -> int | None:
    """The next cumulative page, or ``None`` when everything is shown."""
    return None if remaining(page, total, page_size) == 0 else max(0, int(page)) + 1


def position_label(page: int, total: int, page_size: int = PAGE_SIZE) -> str:
    shown = visible_count(page, total, page_size)
    if total <= 0:
        return "0 fixtures"
    if shown >= total:
        return f"All {total} fixtures shown"
    return f"{shown} of {total} fixtures shown"
