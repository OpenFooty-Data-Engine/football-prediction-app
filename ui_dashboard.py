"""Dashboard numbers, computed from real inputs and labelled with their state.

The rule this module exists to enforce: a value that is absent, unknown, not
configured or failed is never rendered as ``0``. A real zero is a fact and is
shown as ``0``; everything else carries a state the page turns into words.

Nothing here calls Streamlit, so every rule is testable without a runtime. The
inputs are the same objects the pages already read: catalogue rows, stored stage
records, the ledger evaluation and the probability mapping.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Iterable, Mapping, Sequence

from utc_time import as_utc

# Value states. ``value`` and ``zero`` are facts; the rest are absences of one
# kind or another, and each has its own wording on the page.
VALUE = "value"
ZERO = "zero"
UNKNOWN = "unknown"
NOT_CONFIGURED = "not_configured"
ERROR = "error"
PARTIAL = "partial"
INSUFFICIENT = "insufficient"

STATE_LABELS = {
    VALUE: "Available",
    ZERO: "None recorded",
    UNKNOWN: "Unknown",
    NOT_CONFIGURED: "Not configured",
    ERROR: "Unavailable",
    PARTIAL: "Partly ready",
    INSUFFICIENT: "Below sample minimum",
}

DASH = "—"


def _plural(count: int, singular: str, plural: str | None = None) -> str:
    """One fixture is not "1 fixtures"; the message is read, not parsed."""
    return singular if int(count) == 1 else (plural or f"{singular}s")


@dataclass(frozen=True)
class Metric:
    """One dashboard figure, with the state that explains how to read it."""

    label: str
    value: str
    state: str
    detail: str = ""

    @property
    def is_unknown(self) -> bool:
        return self.state not in {VALUE, ZERO}

    @property
    def state_label(self) -> str:
        return STATE_LABELS.get(self.state, STATE_LABELS[UNKNOWN])


def count_metric(
    label: str,
    count: Any,
    *,
    detail: str = "",
    missing_state: str = UNKNOWN,
) -> Metric:
    """A count as a metric: ``0`` when the count really is zero.

    ``None`` means the source did not answer, which is not the same statement as
    "there are none", so it renders the dash and carries the missing state.
    """
    if count is None or isinstance(count, bool):
        return Metric(label, DASH, missing_state, detail)
    try:
        number = int(count)
    except (TypeError, ValueError):
        return Metric(label, DASH, missing_state, detail)
    if number < 0:
        return Metric(label, DASH, missing_state, detail)
    return Metric(label, str(number), ZERO if number == 0 else VALUE, detail)


def text_metric(
    label: str,
    value: Any,
    *,
    detail: str = "",
    missing_state: str = UNKNOWN,
) -> Metric:
    """A non-numeric figure (a version, a timestamp) with the same state rule."""
    text = str(value or "").strip()
    if not text:
        return Metric(label, DASH, missing_state, detail)
    return Metric(label, text, VALUE, detail)


def _kickoff(row: Mapping[str, Any]) -> datetime | None:
    return as_utc(row.get("kickoff_utc"))


def catalogue_snapshot(
    rows: Sequence[Mapping[str, Any]] | None,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Counts over the catalogue, split by kick-off and by core-input readiness.

    Every count is derived from the kick-off clock alone, so the parts add up to
    the total and a lifecycle flag cannot contradict a tile beside it.
    """
    moment = now or datetime.now(UTC)
    if rows is None:
        return {
            "total": None,
            "upcoming": None,
            "past": None,
            "undated": None,
            "awaiting_data": None,
            "ready_upcoming": None,
            "competitions": None,
            "team_statistic_rows": None,
            "player_statistic_rows": None,
            "next_kickoff_utc": None,
        }
    materialized = [row for row in rows if isinstance(row, Mapping)]
    upcoming: list[Mapping[str, Any]] = []
    past: list[Mapping[str, Any]] = []
    undated: list[Mapping[str, Any]] = []
    for row in materialized:
        kickoff = _kickoff(row)
        if kickoff is None:
            undated.append(row)
        elif kickoff >= moment:
            upcoming.append(row)
        else:
            past.append(row)
    ready_upcoming = [
        row for row in upcoming if row.get("core_input_status") == "core_inputs_present"
    ]
    awaiting = [row for row in upcoming if row.get("core_input_status") != "core_inputs_present"]
    competitions = {
        str(row.get("competition_name") or "").strip() for row in materialized
    }
    competitions.discard("")
    next_kickoff = min((_kickoff(row) for row in upcoming), default=None)
    return {
        "total": len(materialized),
        "upcoming": len(upcoming),
        "past": len(past),
        "undated": len(undated),
        "awaiting_data": len(awaiting),
        "ready_upcoming": len(ready_upcoming),
        "competitions": len(competitions),
        "team_statistic_rows": sum(int(row.get("team_statistic_count") or 0) for row in materialized),
        "player_statistic_rows": sum(int(row.get("player_statistic_count") or 0) for row in materialized),
        "next_kickoff_utc": next_kickoff,
    }


def readiness_snapshot(catalogue: Mapping[str, Any] | None) -> dict[str, Any]:
    """Whether a forecast can exist, in one sentence and one state.

    Three different situations share one visual treatment otherwise: no data at
    all, data without complete inputs, and data ready for the model gate.
    """
    if not catalogue or catalogue.get("total") is None:
        return {
            "state": UNKNOWN,
            "headline": "Readiness unknown",
            "detail": "The catalogue has not been read yet, so readiness cannot be stated.",
        }
    total = catalogue.get("total") or 0
    upcoming = catalogue.get("upcoming") or 0
    ready = catalogue.get("ready_upcoming") or 0
    if total == 0:
        return {
            "state": UNKNOWN,
            "headline": "No fixtures in the catalogue",
            "detail": "The read-only views returned no fixtures, so there is nothing to assess.",
        }
    if upcoming == 0:
        return {
            "state": ZERO,
            "headline": "No upcoming fixture",
            "detail": (
                f"All {total} catalogue fixtures have already kicked off. Prediction "
                "readiness applies to fixtures that have not started."
            ),
        }
    if ready == 0:
        return {
            "state": ERROR,
            "headline": "No upcoming fixture has complete core inputs",
            "detail": (
                f"{upcoming} upcoming fixtures are in scope and none carries the full "
                "core input set. Missing values are never imputed, so no forecast can "
                "be produced for them."
            ),
        }
    if ready < upcoming:
        return {
            "state": PARTIAL,
            "headline": (
                f"{ready} of {upcoming} upcoming {_plural(upcoming, 'fixture')} "
                f"{'has' if ready == 1 else 'have'} complete core inputs"
            ),
            "detail": (
                f"{upcoming - ready} {_plural(upcoming - ready, 'fixture')} "
                f"{'is' if upcoming - ready == 1 else 'are'} still missing mandatory "
                "inputs. A "
                "complete input set is necessary but not sufficient: the model "
                "component evidence gate still decides whether a forecast may run."
            ),
        }
    return {
        "state": VALUE,
        "headline": f"All {upcoming} upcoming fixtures have complete core inputs",
        "detail": (
            "Complete inputs are necessary but not sufficient. The model component "
            "evidence gate and the stored stage rules still decide whether a forecast "
            "exists for a given fixture."
        ),
    }


def stage_snapshot(records: Iterable[Mapping[str, Any]] | None) -> dict[str, Any]:
    """Stored forecasts, counted per fixture, with the latest moment recorded."""
    if records is None:
        return {"records": None, "fixtures": None, "latest_predicted_at_utc": None}
    materialized = [dict(record) for record in records if isinstance(record, Mapping)]
    fixture_ids = {
        str(record.get("fixture_id")) for record in materialized if record.get("fixture_id")
    }
    moments = [
        moment
        for record in materialized
        if (moment := as_utc(record.get("predicted_at_utc"))) is not None
    ]
    latest = max(moments) if moments else None
    return {
        "records": len(materialized),
        "fixtures": len(fixture_ids),
        "latest_predicted_at_utc": latest.isoformat().replace("+00:00", "Z") if latest else None,
    }


def evaluation_snapshot(ledger: Mapping[str, Any] | None) -> dict[str, Any]:
    """The verified evaluation sample, or the reason there is no figure."""
    if not ledger:
        return {"verified": None, "state": UNKNOWN, "message": ""}
    sample = ledger.get("evaluation_sample_assessment") or {}
    verified = sample.get("verified_unique_fixtures")
    status = str(sample.get("status") or "")
    if verified is None:
        return {"verified": None, "state": UNKNOWN, "message": sample.get("message") or ""}
    state = ZERO if int(verified) == 0 else VALUE
    if status in {"insufficient_sample", "no_verified_results"}:
        # A number below the descriptive minimum is not a performance claim.
        state = INSUFFICIENT
    return {"verified": int(verified), "state": state, "message": sample.get("message") or ""}


def recent_activity(
    records: Iterable[Mapping[str, Any]] | None,
    *,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """The latest stored stages, newest first, with the facts that identify them."""
    if not records:
        return []
    materialized = [dict(record) for record in records if isinstance(record, Mapping)]
    dated = [record for record in materialized if as_utc(record.get("predicted_at_utc"))]
    ordered = sorted(
        dated,
        key=lambda record: as_utc(record.get("predicted_at_utc")),
        reverse=True,
    )
    activity: list[dict[str, Any]] = []
    for record in ordered[: max(0, int(limit))]:
        probabilities = record.get("probabilities") or {}
        home = record.get("home_team") or record.get("home_team_name")
        away = record.get("away_team") or record.get("away_team_name")
        activity.append(
            {
                "fixture_id": record.get("fixture_id"),
                "match": f"{home} vs {away}" if home and away else str(record.get("fixture_id") or "")[:8],
                "stage": str(record.get("stage") or "unknown").title(),
                "predicted_at_utc": record.get("predicted_at_utc"),
                "home": probabilities.get("home"),
                "draw": probabilities.get("draw"),
                "away": probabilities.get("away"),
            }
        )
    return activity


def data_source_state(*, configured: bool, error: str | None = None) -> dict[str, str]:
    """The one place that decides how the data source is described."""
    if not configured:
        return {
            "state": NOT_CONFIGURED,
            "label": "Not configured",
            "detail": "No read-only Neon URL is set, so no fixture data can be read.",
        }
    if error:
        return {
            "state": ERROR,
            "label": "Unavailable",
            "detail": f"The read-only views could not be read ({error}).",
        }
    return {
        "state": VALUE,
        "label": "Connected",
        "detail": "Reading the versioned read-only views.",
    }


def dashboard_metrics(
    *,
    catalogue: Mapping[str, Any] | None,
    stages: Mapping[str, Any] | None,
    evaluation: Mapping[str, Any] | None,
    lab_configured: bool,
) -> list[Metric]:
    """The six headline figures, in reading order.

    A Lab figure whose database is not configured says so rather than borrowing
    the catalogue's state: the two stores are different, and conflating them was
    how an empty local file once read as zero performance.
    """
    catalogue = catalogue or {}
    stages = stages or {}
    lab_state = VALUE if lab_configured else NOT_CONFIGURED
    lab_detail = "" if lab_configured else "Prediction Lab database is not configured."
    evaluation_state = (evaluation or {}).get("state")
    return [
        count_metric(
            "Upcoming fixtures",
            catalogue.get("upcoming"),
            detail=f"{catalogue.get('competitions') or 0} competitions in the catalogue"
            if catalogue.get("competitions") is not None
            else "",
        ),
        count_metric(
            "Awaiting data",
            catalogue.get("awaiting_data"),
            detail="Upcoming fixtures without the full core input set",
        ),
        count_metric(
            "Forecasts stored",
            stages.get("fixtures") if lab_configured else None,
            detail=lab_detail or f"{stages.get('records') or 0} stage records",
            missing_state=lab_state,
        ),
        count_metric(
            "Verified evaluations",
            (evaluation or {}).get("verified") if lab_configured else None,
            detail=lab_detail
            or ("Below the descriptive sample minimum" if evaluation_state == "insufficient" else ""),
            missing_state=lab_state,
        ),
        count_metric(
            "Team-statistic rows",
            catalogue.get("team_statistic_rows"),
            detail="Accepted rows across the catalogue",
        ),
        count_metric(
            "Player-statistic rows",
            catalogue.get("player_statistic_rows"),
            detail="Accepted rows across the catalogue",
        ),
    ]
