"""Design system for the app: tokens, one stylesheet, and small components.

Every page renders through these builders, so a card looks the same on the
dashboard, in the catalogue and in the Lab, and a status always reads as a word
plus a colour. The builders return HTML strings and never touch the database, so
they are testable without a Streamlit runtime.

Anything that comes from the database is escaped: team names, competition names,
metric names and provenance URLs are data, not markup.
"""
from __future__ import annotations

from html import escape
from typing import Iterable

# One palette, referenced by the stylesheet below and by the tests.
TOKENS: dict[str, str] = {
    "bg": "#0B1220",
    "surface": "#111A2B",
    "surface_2": "#16213A",
    "border": "rgba(148, 163, 184, 0.16)",
    "border_strong": "rgba(148, 163, 184, 0.28)",
    "text": "#F8FAFC",
    "muted": "#9AA8BE",
    "accent": "#22C55E",
    "accent_soft": "rgba(34, 197, 94, 0.14)",
    "warn": "#F59E0B",
    "warn_soft": "rgba(245, 158, 11, 0.14)",
    "err": "#F87171",
    "err_soft": "rgba(248, 113, 113, 0.14)",
    "info": "#60A5FA",
    "info_soft": "rgba(96, 165, 250, 0.14)",
}

STATES = ("ok", "warn", "err", "info", "unknown")

_FONT_STACK = (
    '"Inter", "Inter var", system-ui, -apple-system, "Segoe UI", Roboto, '
    '"Helvetica Neue", Arial, sans-serif'
)

CSS = f"""
:root {{
  --of-bg: {TOKENS['bg']};
  --of-surface: {TOKENS['surface']};
  --of-surface-2: {TOKENS['surface_2']};
  --of-border: {TOKENS['border']};
  --of-border-strong: {TOKENS['border_strong']};
  --of-text: {TOKENS['text']};
  --of-muted: {TOKENS['muted']};
  --of-accent: {TOKENS['accent']};
  --of-radius: 14px;
  --of-radius-sm: 10px;
}}

html, body, [class*="css"], .stApp {{
  font-family: {_FONT_STACK};
  -webkit-font-smoothing: antialiased;
}}

.stApp {{ background: var(--of-bg); }}

/* Content width: one column on a phone, room for a grid on a desktop. */
.block-container {{
  padding-top: 2.2rem;
  padding-bottom: 3rem;
  max-width: 1080px;
}}

h1, h2, h3 {{ letter-spacing: -0.02em; color: var(--of-text); }}
h1 {{ font-size: clamp(1.5rem, 3.4vw, 1.95rem); font-weight: 650; line-height: 1.2; }}
h2 {{ font-size: 1.12rem; font-weight: 620; margin-top: 0.2rem; }}
h3 {{ font-size: 1rem; font-weight: 600; }}
p, li, .stMarkdown {{ font-size: 0.95rem; line-height: 1.55; }}

/* Hero */
.of-hero {{
  border: 1px solid var(--of-border);
  background: var(--of-surface);
  border-radius: var(--of-radius);
  padding: 1.15rem 1.25rem;
  margin-bottom: 1rem;
}}
.of-hero__eyebrow {{
  font-size: 0.72rem;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: var(--of-muted);
  margin: 0 0 0.35rem 0;
}}
.of-hero__title {{
  font-size: clamp(1.45rem, 3.6vw, 1.9rem);
  font-weight: 660;
  line-height: 1.18;
  margin: 0;
  color: var(--of-text);
}}
.of-hero__subtitle {{
  color: var(--of-muted);
  margin: 0.45rem 0 0 0;
  font-size: 0.95rem;
  max-width: 62ch;
}}
.of-hero__meta {{
  display: flex;
  flex-wrap: wrap;
  gap: 0.4rem;
  margin-top: 0.85rem;
}}

/* Status pill: the word carries the state, the colour repeats it. */
.of-pill {{
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
  padding: 0.18rem 0.55rem;
  border-radius: 999px;
  border: 1px solid var(--of-border-strong);
  font-size: 0.76rem;
  font-weight: 560;
  line-height: 1.5;
  white-space: nowrap;
  color: var(--of-text);
  background: var(--of-surface-2);
}}
.of-pill--ok {{ background: {TOKENS['accent_soft']}; border-color: rgba(34,197,94,0.45); color: #BBF7D0; }}
.of-pill--warn {{ background: {TOKENS['warn_soft']}; border-color: rgba(245,158,11,0.45); color: #FDE68A; }}
.of-pill--err {{ background: {TOKENS['err_soft']}; border-color: rgba(248,113,113,0.45); color: #FECACA; }}
.of-pill--info {{ background: {TOKENS['info_soft']}; border-color: rgba(96,165,250,0.45); color: #BFDBFE; }}
.of-pill--unknown {{ color: var(--of-muted); }}
.of-pill__dot {{ width: 0.42rem; height: 0.42rem; border-radius: 50%; background: currentColor; }}

/* KPI card */
.of-kpi {{
  border: 1px solid var(--of-border);
  background: var(--of-surface);
  border-radius: var(--of-radius);
  padding: 0.85rem 0.95rem;
  height: 100%;
}}
.of-kpi__label {{
  font-size: 0.76rem;
  text-transform: uppercase;
  letter-spacing: 0.08em;
  color: var(--of-muted);
  margin: 0 0 0.3rem 0;
}}
.of-kpi__value {{
  font-size: 1.55rem;
  font-weight: 640;
  font-variant-numeric: tabular-nums;
  line-height: 1.15;
  margin: 0;
  color: var(--of-text);
  overflow-wrap: anywhere;
}}
.of-kpi__value--unknown {{ color: var(--of-muted); font-size: 1.1rem; font-weight: 560; }}
.of-kpi__detail {{ margin: 0.35rem 0 0 0; font-size: 0.8rem; color: var(--of-muted); }}

/* Panel */
.of-panel {{
  border: 1px solid var(--of-border);
  background: var(--of-surface);
  border-radius: var(--of-radius);
  padding: 0.95rem 1rem;
  margin: 0.25rem 0 1rem 0;
}}
.of-panel__title {{ margin: 0 0 0.15rem 0; font-size: 1rem; font-weight: 620; }}
.of-panel__body {{ margin: 0.4rem 0 0 0; color: var(--of-muted); font-size: 0.9rem; }}

/* Definition rows */
.of-defs {{ margin: 0; }}
.of-defs__row {{
  display: flex;
  justify-content: space-between;
  gap: 1rem;
  padding: 0.42rem 0;
  border-bottom: 1px solid var(--of-border);
}}
.of-defs__row:last-child {{ border-bottom: none; }}
.of-defs__key {{ color: var(--of-muted); font-size: 0.85rem; }}
.of-defs__value {{
  color: var(--of-text);
  font-size: 0.88rem;
  font-variant-numeric: tabular-nums;
  text-align: right;
  overflow-wrap: anywhere;
}}

/* Shortcut cards */
.of-links {{ display: grid; gap: 0.7rem; grid-template-columns: 1fr; }}
.of-link {{
  display: block;
  border: 1px solid var(--of-border);
  background: var(--of-surface);
  border-radius: var(--of-radius);
  padding: 0.9rem 1rem;
  text-decoration: none !important;
  transition: border-color 120ms ease, background 120ms ease;
}}
.of-link:hover {{ border-color: rgba(34,197,94,0.55); background: #131E33; }}
.of-link__title {{ color: var(--of-text); font-weight: 620; font-size: 0.98rem; }}
.of-link__body {{ color: var(--of-muted); font-size: 0.85rem; margin-top: 0.2rem; }}
.of-link__meta {{ color: var(--of-accent); font-size: 0.8rem; margin-top: 0.45rem; }}

/* Fixture card */
.of-fixture {{
  border: 1px solid var(--of-border);
  background: var(--of-surface);
  border-radius: var(--of-radius);
  padding: 0.85rem 0.95rem;
  margin-bottom: 0.6rem;
}}
.of-fixture__top {{
  display: flex;
  justify-content: space-between;
  gap: 0.75rem;
  flex-wrap: wrap;
  color: var(--of-muted);
  font-size: 0.78rem;
  text-transform: uppercase;
  letter-spacing: 0.06em;
}}
.of-fixture__teams {{
  font-size: 1.02rem;
  font-weight: 620;
  margin: 0.35rem 0 0 0;
  color: var(--of-text);
  overflow-wrap: anywhere;
}}
.of-fixture__meta {{
  display: flex;
  flex-wrap: wrap;
  gap: 0.4rem;
  margin-top: 0.55rem;
}}
.of-fixture__foot {{
  display: flex;
  flex-wrap: wrap;
  gap: 0.9rem;
  margin-top: 0.55rem;
  color: var(--of-muted);
  font-size: 0.8rem;
}}

/* Provenance: a long URL must never stretch the layout. */
.of-url {{
  display: inline-block;
  max-width: min(46ch, 100%);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  vertical-align: bottom;
  color: var(--of-muted);
  font-size: 0.8rem;
}}

.of-muted {{ color: var(--of-muted); font-size: 0.85rem; }}
.of-note {{
  border-left: 3px solid var(--of-border-strong);
  padding: 0.5rem 0.75rem;
  margin: 0.6rem 0;
  background: var(--of-surface);
  border-radius: 0 var(--of-radius-sm) var(--of-radius-sm) 0;
  font-size: 0.88rem;
  color: var(--of-text);
}}
.of-note--info {{ border-left-color: {TOKENS['info']}; }}
.of-note--warn {{ border-left-color: {TOKENS['warn']}; }}
.of-note--err {{ border-left-color: {TOKENS['err']}; }}
.of-note--ok {{ border-left-color: {TOKENS['accent']}; }}

/* Streamlit widgets */
[data-testid="stMetric"] {{
  border: 1px solid var(--of-border);
  background: var(--of-surface);
  border-radius: var(--of-radius);
  padding: 0.8rem 0.95rem;
}}
[data-testid="stMetricValue"] {{ font-size: 1.5rem; font-variant-numeric: tabular-nums; }}
[data-testid="stMetricLabel"] {{ color: var(--of-muted); }}

.stButton > button, [data-testid="stBaseButton-secondary"] {{
  border-radius: var(--of-radius-sm);
  border: 1px solid var(--of-border-strong);
  background: var(--of-surface-2);
  color: var(--of-text);
  font-weight: 560;
  min-height: 2.5rem;
}}
.stButton > button:hover {{ border-color: var(--of-accent); color: var(--of-text); }}

[data-baseweb="tab-list"] {{
  gap: 0.25rem;
  overflow-x: auto;
  scrollbar-width: none;
}}
[data-baseweb="tab-list"]::-webkit-scrollbar {{ display: none; }}
[data-baseweb="tab"] {{
  border-radius: 999px;
  padding: 0.35rem 0.85rem;
  font-weight: 560;
}}
[data-baseweb="tab"][aria-selected="true"] {{
  background: {TOKENS['accent_soft']};
  color: var(--of-text);
}}

[data-testid="stExpander"] details {{
  border: 1px solid var(--of-border);
  border-radius: var(--of-radius);
  background: var(--of-surface);
}}
[data-testid="stDataFrame"] {{ border: 1px solid var(--of-border); border-radius: var(--of-radius); }}

[data-testid="stSidebar"] {{
  background: var(--of-surface);
  border-right: 1px solid var(--of-border);
}}
[data-testid="stSidebarNav"] {{ padding-top: 0.4rem; }}

/* Accessibility */
a:focus-visible, button:focus-visible, [data-baseweb="tab"]:focus-visible,
input:focus-visible, summary:focus-visible, [tabindex]:focus-visible {{
  outline: 2px solid var(--of-accent);
  outline-offset: 2px;
}}
.of-skip {{
  position: absolute;
  left: -9999px;
  top: 0;
  background: var(--of-accent);
  color: #06210F;
  padding: 0.5rem 0.9rem;
  border-radius: 0 0 var(--of-radius-sm) 0;
  font-weight: 600;
  z-index: 1000;
}}
.of-skip:focus {{ left: 0; }}

@media (prefers-reduced-motion: reduce) {{
  * {{ transition: none !important; animation: none !important; }}
}}

@media (min-width: 640px) {{
  .of-links {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
}}
@media (min-width: 960px) {{
  .of-links {{ grid-template-columns: repeat(3, minmax(0, 1fr)); }}
}}
@media (max-width: 639px) {{
  .block-container {{ padding-left: 0.9rem; padding-right: 0.9rem; }}
  /* A three-card row is unreadable at 360 pixels: stack it. */
  [data-testid="stHorizontalBlock"] {{ flex-wrap: wrap; gap: 0.6rem; }}
  [data-testid="stColumn"] {{ flex: 1 1 100%; width: 100%; min-width: 100%; }}
  .of-hero {{ padding: 1rem; }}
  .of-kpi__value {{ font-size: 1.35rem; }}
  .of-defs__row {{ flex-direction: column; gap: 0.15rem; }}
  .of-defs__value {{ text-align: left; }}
}}
"""


def esc(value: object) -> str:
    """Escape a value for HTML, including quotes, and keep ``None`` visible.

    A missing value renders as an em dash rather than the word ``None``: the dash
    is the app's one spelling for "not available" and it never reads as data.
    """
    if value is None:
        return "—"
    return escape(str(value), quote=True)


def inject(st) -> None:
    """Render the stylesheet and the skip link once per page run.

    ``st.html`` keeps the stylesheet out of the Markdown stream, so a page's
    readable text stays separate from its presentation.
    """
    st.html(f"<style>{CSS}</style>")
    st.html('<a class="of-skip" href="#main">Skip to content</a>')


def status_pill(label: str, state: str = "unknown") -> str:
    """A status as a word plus a colour; the word is always present."""
    css_state = state if state in STATES else "unknown"
    return (
        f'<span class="of-pill of-pill--{css_state}">'
        f'<span class="of-pill__dot" aria-hidden="true"></span>{esc(label)}</span>'
    )


def pill_row(pills: Iterable[str]) -> str:
    """A wrapped row of pills."""
    return '<div class="of-hero__meta">' + "".join(pills) + "</div>"


def hero(title: str, subtitle: str = "", *, eyebrow: str = "", pills: Iterable[str] = ()) -> str:
    """The one ``h1`` on a page, with an optional eyebrow and status pills."""
    parts = ['<div class="of-hero">']
    if eyebrow:
        parts.append(f'<p class="of-hero__eyebrow">{esc(eyebrow)}</p>')
    parts.append(f'<h1 class="of-hero__title">{esc(title)}</h1>')
    if subtitle:
        parts.append(f'<p class="of-hero__subtitle">{esc(subtitle)}</p>')
    collected = list(pills)
    if collected:
        parts.append(pill_row(collected))
    parts.append("</div>")
    return "".join(parts)


def kpi(label: str, value: str, *, detail: str | None = None, unknown: bool = False) -> str:
    """One metric card. ``value`` is formatted by the caller, never raw data."""
    value_class = "of-kpi__value of-kpi__value--unknown" if unknown else "of-kpi__value"
    detail_html = f'<p class="of-kpi__detail">{esc(detail)}</p>' if detail else ""
    return (
        f'<div class="of-kpi"><p class="of-kpi__label">{esc(label)}</p>'
        f'<p class="{value_class}">{esc(value)}</p>{detail_html}</div>'
    )


def panel(title: str, body: str = "", *, extra: str = "") -> str:
    """A titled panel: used for the readiness explanation and status blocks."""
    body_html = f'<p class="of-panel__body">{body}</p>' if body else ""
    return (
        f'<div class="of-panel"><p class="of-panel__title">{esc(title)}</p>'
        f"{body_html}{extra}</div>"
    )


def definition_list(pairs: Iterable[tuple[str, object]]) -> str:
    """Label/value rows for system information, without a table."""
    rows = "".join(
        f'<div class="of-defs__row"><span class="of-defs__key">{esc(key)}</span>'
        f'<span class="of-defs__value">{esc(value)}</span></div>'
        for key, value in pairs
    )
    return f'<div class="of-defs">{rows}</div>'


def link_card(href: str, title: str, body: str = "", *, meta: str = "") -> str:
    """A shortcut rendered as a real anchor, so it works without a page registry."""
    meta_html = f'<div class="of-link__meta">{esc(meta)}</div>' if meta else ""
    body_html = f'<div class="of-link__body">{esc(body)}</div>' if body else ""
    return (
        f'<a class="of-link" href="{esc(href)}">'
        f'<div class="of-link__title">{esc(title)}</div>{body_html}{meta_html}</a>'
    )


def link_grid(cards: Iterable[str]) -> str:
    return '<div class="of-links">' + "".join(cards) + "</div>"


def note(text: str, level: str = "info") -> str:
    """An inline note; ``level`` colours the rule, the text states the meaning."""
    css_level = level if level in {"info", "warn", "err", "ok"} else "info"
    return f'<div class="of-note of-note--{css_level}">{esc(text)}</div>'


def fixture_card(
    *,
    home: object,
    away: object,
    competition: object,
    kickoff: object,
    pills: Iterable[str] = (),
    facts: Iterable[str] = (),
    action: str = "",
) -> str:
    """A fixture as a card: teams first, then the facts that decide readiness."""
    collected = list(pills)
    facts_html = "".join(f"<span>{esc(fact)}</span>" for fact in facts)
    return (
        '<div class="of-fixture">'
        f'<div class="of-fixture__top"><span>{esc(competition)}</span>'
        f"<span>{esc(kickoff)}</span></div>"
        f'<p class="of-fixture__teams">{esc(home)} vs {esc(away)}</p>'
        f'<div class="of-fixture__meta">{"".join(collected)}</div>'
        f'<div class="of-fixture__foot">{facts_html}{action}</div>'
        "</div>"
    )


def url(value: object) -> str:
    """A provenance link that truncates instead of stretching the layout."""
    if not value:
        return '<span class="of-muted">no source URL</span>'
    text = str(value)
    return (
        f'<a class="of-url" href="{esc(text)}" title="{esc(text)}" '
        f'target="_blank" rel="noopener noreferrer">{esc(text)}</a>'
    )


def empty_state(title: str, body: str = "", *, action_href: str = "", action_label: str = "") -> str:
    """An honest empty state: what is missing, and where to go instead."""
    action = (
        f'<div class="of-link__meta"><a href="{esc(action_href)}">{esc(action_label)}</a></div>'
        if action_href and action_label
        else ""
    )
    body_html = f'<p class="of-panel__body">{esc(body)}</p>' if body else ""
    return f'<div class="of-panel"><p class="of-panel__title">{esc(title)}</p>{body_html}{action}</div>'


def section(st, title: str, description: str = "") -> None:
    """A real heading for assistive technology, with an optional description."""
    st.subheader(title)
    if description:
        st.caption(description)


def render(st, html: str) -> None:
    st.markdown(html, unsafe_allow_html=True)

