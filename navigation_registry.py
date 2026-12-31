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

WORKSPACES: tuple[str, ...] = (
    "Explore",
    "Predict",
    "Evaluate",
    "System & Support",
    "Personal",
)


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
        workspace="System & Support",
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
        workspace="System & Support",
        description=(
            "The deployed build, data sources, schema check, guarantees, "
            "glossary and release notes."
        ),
        keywords=("system", "build", "deployment", "schema", "health", "settings"),
    ),
    PageSpec(
        key="settings",
        file="views/13_Settings.py",
        title="Settings",
        url_path="Settings",
        workspace="System & Support",
        description=(
            "Session appearance, timezone, default landing page, favourite teams "
            "and competitions, saved views and a reset for every preference."
        ),
        keywords=("settings", "appearance", "theme", "timezone", "preferences", "favourite"),
    ),
    PageSpec(
        key="about",
        file="views/14_About.py",
        title="About",
        url_path="About",
        workspace="System & Support",
        description=(
            "What OpenFooty is, the seven-component model with its frozen weights, "
            "the evidence and verification philosophy, limitations and build identity."
        ),
        keywords=("about", "mission", "model", "weights", "evidence", "build", "version"),
    ),
    PageSpec(
        key="help",
        file="views/15_Help.py",
        title="Help & Guide",
        url_path="Help",
        workspace="System & Support",
        description=(
            "Getting started, how navigation, fixtures, prediction stages, "
            "readiness and model performance work, the FAQ and the glossary."
        ),
        keywords=("help", "guide", "faq", "glossary", "tutorial", "readiness", "stages"),
    ),
    PageSpec(
        key="feedback",
        file="views/16_Feedback.py",
        title="Feedback",
        url_path="Feedback",
        workspace="System & Support",
        description=(
            "Report a bug, request a feature, flag incorrect data or send general "
            "feedback, with honest success and failure reporting."
        ),
        keywords=("feedback", "support", "bug", "feature request", "data error", "contact"),
    ),
    PageSpec(
        key="workspace",
        file="views/17_My_Workspace.py",
        title="My Workspace",
        url_path="My_Workspace",
        workspace="Personal",
        description=(
            "This session's favourites, recently viewed fixtures, saved views and "
            "recently visited destinations."
        ),
        keywords=("workspace", "personal", "favourites", "recent", "saved views", "session"),
    ),
    PageSpec(
        key="alerts",
        file="views/18_Alerts.py",
        title="Alerts",
        url_path="Alerts",
        workspace="Personal",
        description=(
            "Upcoming fixtures for your favourite teams, readiness warnings and "
            "any application announcement, based only on data the app already holds."
        ),
        keywords=("alerts", "updates", "notifications", "readiness", "announcements"),
    ),
    PageSpec(
        key="privacy",
        file="views/19_Privacy.py",
        title="Privacy",
        url_path="Privacy",
        workspace="System & Support",
        description=(
            "What the app reads, the session-only preferences, prediction-stage "
            "storage, database access separation and diagnostic reporting."
        ),
        keywords=("privacy", "data policy", "retention", "session", "security"),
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
