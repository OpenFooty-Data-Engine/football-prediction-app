"""The one registry of workspaces, pages and their descriptions.

``app.py`` builds ``st.navigation`` from this file, and every page imports it for
its breadcrumb trail. Search reads the same descriptions, so a destination
cannot exist in the navigation and be missing from search (or the reverse).

There are no Streamlit calls here on purpose: importing this module outside a
script run is safe, which is what lets the registry be unit-tested and imported
by ``ui_search``.
"""
from __future__ import annotations

from dataclasses import dataclass

WORKSPACES: tuple[str, ...] = ("Explore", "Predict", "Evaluate", "System")


@dataclass(frozen=True)
class PageSpec:
    """One destination: its file, stable URL, workspace and search text."""

    key: str
    file: str
    title: str
    url_path: str
    workspace: str
    description: str
    keywords: tuple[str, ...] = ()
    default: bool = False

    @property
    def href(self) -> str:
        return f"/{self.url_path}" if self.url_path else "/"


PAGES: tuple[PageSpec, ...] = (
    PageSpec(
        key="home",
        file="views/0_Dashboard.py",
        title="Dashboard",
        url_path="",
        workspace="Explore",
        description=(
            "Matchday overview: what the data knows, which fixtures are ready, "
            "recent forecasts and shortcuts into the rest of the product."
        ),
        keywords=("home", "overview", "matchday", "readiness", "summary"),
        default=True,
    ),
    PageSpec(
        key="fixtures",
        file="views/1_Upcoming_Fixtures.py",
        title="Fixtures",
        url_path="Upcoming_Fixtures",
        workspace="Explore",
        description=(
            "Browse and filter the read-only fixture catalogue by competition, "
            "period, date, team and readiness."
        ),
        keywords=("fixtures", "games", "schedule", "browse", "filter", "upcoming"),
    ),
    PageSpec(
        key="match",
        file="views/7_Match_Centre.py",
        title="Match Centre",
        url_path="Match_Centre",
        workspace="Explore",
        description=(
            "One fixture in full: verified results, statistics, head-to-head, "
            "availability, tactics, the stored forecast and its evidence."
        ),
        keywords=("match", "fixture", "h2h", "tactics", "availability", "result"),
    ),
    PageSpec(
        key="teams",
        file="views/8_Teams.py",
        title="Teams",
        url_path="Teams",
        workspace="Explore",
        description=(
            "A club's verified record, fixtures, evidence coverage and a two-team "
            "comparison of form, goals and data completeness."
        ),
        keywords=("team", "club", "form", "record", "squad", "compare"),
    ),
    PageSpec(
        key="competitions",
        file="views/9_Competitions.py",
        title="Competitions",
        url_path="Competitions",
        workspace="Explore",
        description=(
            "Season, participating teams, fixtures, coverage and readiness for one "
            "competition. Standings are named as not exposed."
        ),
        keywords=("competition", "league", "season", "cup", "table", "standings"),
    ),
    PageSpec(
        key="calendar",
        file="views/10_Calendar.py",
        title="Calendar",
        url_path="Calendar",
        workspace="Explore",
        description=(
            "Day, week and month views of the fixture schedule in the reader's "
            "timezone, with readiness markers and Match Centre links."
        ),
        keywords=("calendar", "schedule", "month", "week", "day", "timezone"),
    ),
    PageSpec(
        key="data",
        file="views/3_OpenFooty_Data.py",
        title="OpenFooty Data",
        url_path="OpenFooty_Data",
        workspace="Explore",
        description=(
            "The evidence behind a fixture, the coverage matrix and the data "
            "explorer for competition, season, team, metric and freshness."
        ),
        keywords=("data", "evidence", "coverage", "provenance", "explorer", "source"),
    ),
    PageSpec(
        key="lab",
        file="views/2_Prediction_Lab.py",
        title="Prediction Lab",
        url_path="Prediction_Lab",
        workspace="Predict",
        description=(
            "One fixture's stored forecast stages, component scores, stage "
            "movement and every readiness gate that allowed or blocked it."
        ),
        keywords=("prediction", "forecast", "lab", "probabilities", "gates", "model"),
    ),
    PageSpec(
        key="history",
        file="views/4_Prediction_History.py",
        title="Prediction History",
        url_path="Prediction_History",
        workspace="Predict",
        description=(
            "Every fixture with a stored stage, its timeline, filters and the "
            "integrity of each stage chain."
        ),
        keywords=("history", "stages", "timeline", "ledger", "past predictions"),
    ),
    PageSpec(
        key="performance",
        file="views/5_Model_Performance.py",
        title="Model Performance",
        url_path="Model_Performance",
        workspace="Evaluate",
        description=(
            "Fit-time mapping validation beside measured forecast performance, "
            "with calibration, competition splits, sample sizes and error patterns."
        ),
        keywords=("performance", "calibration", "brier", "log loss", "accuracy", "errors"),
    ),
    PageSpec(
        key="search",
        file="views/12_Search.py",
        title="Search",
        url_path="Search",
        workspace="System",
        description=(
            "Search pages, fixtures, teams, competitions and stored prediction "
            "records, then jump straight to the destination."
        ),
        keywords=("search", "find", "lookup", "quick navigation"),
    ),
    PageSpec(
        key="system",
        file="views/6_System_Information.py",
        title="System Information",
        url_path="System_Information",
        workspace="System",
        description=(
            "The deployed build, data sources, schema check, guarantees, "
            "glossary and release notes."
        ),
        keywords=("system", "build", "deployment", "schema", "health", "settings"),
    ),
)

PAGES_BY_KEY: dict[str, PageSpec] = {page.key: page for page in PAGES}
PAGES_BY_TITLE: dict[str, PageSpec] = {page.title: page for page in PAGES}


def pages_for(workspace: str) -> tuple[PageSpec, ...]:
    return tuple(page for page in PAGES if page.workspace == workspace)


def href_for(key: str) -> str:
    """The stable URL of a page key, or ``/`` when the key is unknown."""
    page = PAGES_BY_KEY.get(key)
    return page.href if page else "/"


def breadcrumb_trail(
    key: str, *, parent: tuple[str, str] | None = None
) -> tuple[tuple[str, str | None], ...]:
    """Home / workspace / page, or a caller-supplied parent chain.

    A ``None`` href marks the current page; the last entry is always current.
    """
    page = PAGES_BY_KEY.get(key)
    if page is None:
        return (("Home", "/"),)
    if page.key == "home":
        return ()
    if parent is not None:
        return (("Home", "/"), parent, (page.title, None))
    return (("Home", "/"), (page.workspace, None), (page.title, None))


def dock_more_items() -> tuple[tuple[str, str, str], ...]:
    """Secondary destinations for the phone dock's "More" sheet."""
    primary = {"home", "fixtures", "lab"}
    return tuple(
        (page.key, page.title, page.href)
        for page in PAGES
        if page.key not in primary and page.key != "search"
    )
