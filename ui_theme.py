"""Design system for the app: tokens, two themes, one stylesheet, small components.

Every page renders through these builders, so a card looks the same on the
dashboard, in the catalogue and in the Lab, and a status always reads as a word
plus a colour. The builders return HTML strings and never touch the database, so
they are testable without a Streamlit runtime.

Two themes are defined as CSS custom-property blocks: ``Stadium Night`` (the
default, deep navy and charcoal with restrained grass-green accents) and
``Daylight`` (warm neutral backgrounds and dark text). All component CSS reads
the ``--of-*`` variables, so a component never hard-codes a colour.

Anything that comes from the database is escaped: team names, competition names,
metric names and provenance URLs are data, not markup.
"""
from __future__ import annotations

from html import escape
from typing import Iterable, Mapping

from build_info import BUILD_TAG
from navigation_registry import PAGES_BY_KEY, dock_more_items, href_for
from ui_preferences import record_destination

STATES = ("ok", "warn", "err", "info", "unknown")

SEARCH_PAGE = "views/12_Search.py"

# The dock key a page passes to ``inject`` maps to its registry key. The two are
# the same word everywhere except the dashboard (``home``) and the match page.
_ACTIVE_TO_PAGE_KEY = {
    "home": "home",
    "fixtures": "fixtures",
    "match": "match",
    "teams": "teams",
    "competitions": "competitions",
    "calendar": "calendar",
    "data": "data",
    "lab": "lab",
    "history": "history",
    "performance": "performance",
    "comparison": "comparison",
    "search": "search",
    "system": "system",
}

THEME_NIGHT = "night"
THEME_DAY = "day"
THEME_LABEL_NIGHT = "Stadium Night"
THEME_LABEL_DAY = "Daylight"

# The canonical palette, kept for tests and as the source for the Night block.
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
    "pill_ok_text": "#BBF7D0",
    "pill_ok_border": "rgba(34,197,94,0.45)",
    "pill_warn_text": "#FDE68A",
    "pill_warn_border": "rgba(245,158,11,0.45)",
    "pill_err_text": "#FECACA",
    "pill_err_border": "rgba(248,113,113,0.45)",
    "pill_info_text": "#BFDBFE",
    "pill_info_border": "rgba(96,165,250,0.45)",
    "nav_active": "rgba(34, 197, 94, 0.16)",
    "hover_raise": "#131E33",
    "hero_glow": "rgba(34, 197, 94, 0.10)",
    "pitch_line": "rgba(148, 163, 184, 0.05)",
}

DAY_TOKENS: dict[str, str] = {
    "bg": "#F4F6F9",
    "surface": "#FFFFFF",
    "surface_2": "#EAEEF4",
    "border": "rgba(15, 23, 42, 0.12)",
    "border_strong": "rgba(15, 23, 42, 0.22)",
    "text": "#0F172A",
    "muted": "#5B6B7F",
    "accent": "#12703A",
    "accent_soft": "rgba(18, 112, 58, 0.12)",
    "warn": "#9A6700",
    "warn_soft": "rgba(154, 103, 0, 0.12)",
    "err": "#B91C1C",
    "err_soft": "rgba(185, 28, 28, 0.12)",
    "info": "#1D4ED8",
    "info_soft": "rgba(29, 78, 216, 0.12)",
    "pill_ok_text": "#14532D",
    "pill_ok_border": "rgba(21,128,61,0.45)",
    "pill_warn_text": "#78350F",
    "pill_warn_border": "rgba(154,103,0,0.45)",
    "pill_err_text": "#7F1D1D",
    "pill_err_border": "rgba(185,28,28,0.45)",
    "pill_info_text": "#1E3A8A",
    "pill_info_border": "rgba(29,78,216,0.45)",
    "nav_active": "rgba(18, 112, 58, 0.14)",
    "hover_raise": "#F0F4F8",
    "hero_glow": "rgba(21, 128, 61, 0.08)",
    "pitch_line": "rgba(15, 23, 42, 0.05)",
}

_FONT_STACK = (
    '"Inter", "Inter var", system-ui, -apple-system, "Segoe UI", Roboto, '
    '"Helvetica Neue", Arial, sans-serif'
)


# Shape tokens are theme-independent, so they live beside the colour sets.
_SHAPE_TOKENS = {"radius": "14px", "radius_sm": "10px"}


def _vars_block(selector: str, tokens: dict[str, str]) -> str:
    # CSS custom properties are hyphenated: a raw ``surface_2`` key would emit
    # ``--of-surface_2`` and every ``var(--of-surface-2)`` rule would be dropped.
    body = "\n".join(
        f"  --of-{key.replace('_', '-')}: {value};" for key, value in tokens.items()
    )
    return f"{selector} {{\n{body}\n}}"


_SIDEBAR_DAY = {**DAY_TOKENS, "bg": "#EAEEF4", "surface": "#EAEEF4"}


def theme_tokens(theme: str) -> dict[str, str]:
    """The token set for a theme key; ``night`` is the fallback."""
    return DAY_TOKENS if theme == THEME_DAY else TOKENS


def build_css(theme: str) -> str:
    """The full stylesheet for one theme, with its tokens baked into ``:root``.

    The Streamlit runtime does not execute inline ``<script>`` tags inside
    ``st.html``, so the theme cannot be flipped with JavaScript after render.
    Instead the selected theme's variables are written directly into ``:root``
    and the sidebar, and the shared component CSS below reads them.
    """
    tokens = theme_tokens(theme)
    root = _vars_block(":root", {**tokens, **_SHAPE_TOKENS})
    scheme = "light" if theme == THEME_DAY else "dark"
    root += f"\n:root {{ color-scheme: {scheme}; }}"
    sidebar = _vars_block('[data-testid="stSidebar"]', _SIDEBAR_DAY if theme == THEME_DAY else tokens)
    return f"{root}\n{sidebar}\n{CSS}"

_ICONS: dict[str, str] = {
    "home": '<path d="M4 11l8-7 8 7v9a1 1 0 0 1-1 1h-5v-6H8v6H5a1 1 0 0 1-1-1z"/>',
    "fixtures": '<path d="M4 5a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z"/><path d="M8 3v4m8-4v4M4 9h16M7 14h2m6 0h2m-10 4h2"/>',
    "lab": '<path d="M9 3h6l-1 6 5 8a2 2 0 0 1-1.7 3H6.7A2 2 0 0 1 5 17l5-8z"/><path d="M9.5 12h5M10 3h4"/>',
    "history": '<path d="M12 8v4l3 2"/><circle cx="12" cy="12" r="9"/><path d="M3 12H1m0 0v-4m0 0h4"/>',
    "performance": '<path d="M4 20V10m5.3 10V4m5.4 16v-8m5.3 8V7"/>',
    "data": '<path d="M4 5h16v14H4z"/><path d="M4 10h16M10 10v9"/>',
    "system": '<circle cx="12" cy="12" r="3"/><path d="M19 12a7 7 0 0 0-.1-1.2l2-1.5-2-3.4-2.3 1a7 7 0 0 0-2-1.2L14.2 3h-4l-.4 2.7a7 7 0 0 0-2 1.2l-2.4-1-2 3.4 2 1.5A7 7 0 0 0 5 12a7 7 0 0 0 .1 1.2l-2 1.5 2 3.4 2.4-1a7 7 0 0 0 2 1.2l.4 2.7h4l.4-2.7a7 7 0 0 0 2-1.2l2.3 1 2-3.4-2-1.5c.1-.4.1-.8.1-1.2z"/>',
    "more": '<circle cx="5" cy="12" r="1.4"/><circle cx="12" cy="12" r="1.4"/><circle cx="19" cy="12" r="1.4"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="M16 16l5 5"/>',
    "filter": '<path d="M4 5h16l-6 7v6l-4 2v-8z"/>',
    "check": '<path d="M4 12l5 5L20 6"/>',
    "link": '<path d="M10 14a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-1.5 1.5"/><path d="M14 10a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l1.5-1.5"/>',
    "bolt": '<path d="M13 2L4 14h6l-1 8 9-12h-6z"/>',
    "calendar": '<path d="M4 6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z"/><path d="M8 2v4m8-4v4M4 10h16"/>',
    "shield": '<path d="M12 3l7 3v5c0 5-3.2 8.4-7 10-3.8-1.6-7-5-7-10V6z"/>',
    "refresh": '<path d="M20 11A8 8 0 0 0 5.6 6M4 13a8 8 0 0 0 14.4 5"/><path d="M4 3v4h4M20 21v-4h-4"/>',
    "chart": '<path d="M4 19V5m0 14h16"/><path d="M8 16v-5m4 5V9m4 7V7"/>',
    "target": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.4"/>',
    "script": '<path d="M6 3h12a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M9 8h6M9 12h6M9 16h3"/>',
    "chevron": '<path d="M6 9l6 6 6-6"/>',
    "match": '<circle cx="9" cy="14" r="4"/><path d="M12.5 12.5L20 5l2 2-7.5 7.5"/>',
    "teams": '<circle cx="9" cy="9" r="3"/><path d="M3 20a6 6 0 0 1 12 0"/><circle cx="17.5" cy="10" r="2.4"/><path d="M15.5 20a5 5 0 0 1 5.5-4"/>',
    "competition": '<path d="M8 4h8v4a4 4 0 0 1-8 0z"/><path d="M8 6H5a3 3 0 0 0 3 3M16 6h3a3 3 0 0 1-3 3M12 12v4m-3 4h6"/>',
    "compare": '<path d="M4 8h10M11 5l3 3-3 3"/><path d="M20 16H10m3-3l-3 3 3 3"/>',
    "tactics": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M12 4v16"/><circle cx="12" cy="12" r="2.4"/>',
    "bookmark": '<path d="M6 3h12v18l-6-4-6 4z"/>',
    "help": '<circle cx="12" cy="12" r="9"/><path d="M9.4 9a2.6 2.6 0 1 1 3.7 2.4c-.8.4-1.1 1-1.1 1.9"/><circle cx="12" cy="17" r=".7"/>',
    "star": '<path d="M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1-5.4-2.9-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z"/>',
    "bell": '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10 21a2 2 0 0 0 4 0"/>',
    "settings": '<path d="M12 8.6a3.4 3.4 0 1 0 0 6.8 3.4 3.4 0 0 0 0-6.8z"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1a2 2 0 1 1-2.9 2.9l-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.6V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1-1.6 1.7 1.7 0 0 0-1.9.3l-.1.1a2 2 0 1 1-2.9-2.9l.1-.1a1.7 1.7 0 0 0 .3-1.9 1.7 1.7 0 0 0-1.6-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.6-1 1.7 1.7 0 0 0-.3-1.9L4.3 6a2 2 0 1 1 2.9-2.9l.1.1a1.7 1.7 0 0 0 1.9.3h0a1.7 1.7 0 0 0 1-1.6V2a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.6h0a1.7 1.7 0 0 0 1.9-.3l.1-.1A2 2 0 1 1 20 6.3l-.1.1a1.7 1.7 0 0 0-.3 1.9v0a1.7 1.7 0 0 0 1.6 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.6 1z"/>',
}

CSS = f"""
/* ===== Theme-independent base ===== */
html, body, [class*="css"], .stApp {{
  font-family: {_FONT_STACK};
  -webkit-font-smoothing: antialiased;
}}

.stApp {{ background: var(--of-bg); }}

/* Content width: a controlled wide column on desktop, full width on phones. */
.block-container, [data-testid="stMainBlockContainer"] {{
  padding-top: 1.6rem;
  padding-bottom: 5rem;
  max-width: 1240px;
}}

/* Streamlit's markdown/heading CSS bakes the dark-theme text colour into a
   higher-specificity rule, so the token colour needs matching specificity to
   win in the Daylight theme. */
h1, h2, h3,
[data-testid="stHeading"],
.stMarkdown h1, .stMarkdown h2, .stMarkdown h3,
[data-testid="stMarkdownContainer"] h1,
[data-testid="stMarkdownContainer"] h2,
[data-testid="stMarkdownContainer"] h3 {{ letter-spacing: -0.02em; color: var(--of-text) !important; }}
h1 {{ font-size: clamp(1.5rem, 3.4vw, 2rem); font-weight: 700; line-height: 1.18; }}
h2 {{ font-size: 1.12rem; font-weight: 650; margin-top: 0.2rem; }}
h3 {{ font-size: 1rem; font-weight: 600; }}
p, li, .stMarkdown, .stMarkdown div {{ color: var(--of-text); }}
p, li, .stMarkdown {{ font-size: 0.95rem; line-height: 1.55; }}

/* Streamlit styles markdown anchors with a container-scoped rule
   (.st-emotion-cache-… a), which outranks a bare `a`; match its specificity. */
a, .stApp a, .stApp .stMarkdown a, .stApp [data-testid="stMarkdownContainer"] a {{ color: var(--of-accent); }}

/* ===== Pitch motif behind hero surfaces ===== */
.of-hero {{
  position: relative;
  overflow: hidden;
}}
.of-hero::before {{
  content: "";
  position: absolute;
  inset: 0;
  pointer-events: none;
  background:
    radial-gradient(circle at 85% 18%, transparent 9%, transparent 10%, var(--of-pitch-line) 10%, transparent 10.7%),
    linear-gradient(var(--of-pitch-line) 1px, transparent 1px),
    linear-gradient(90deg, var(--of-pitch-line) 1px, transparent 1px);
  background-size: auto, 100% 33.33%, 33.33% 100%;
  opacity: 0.7;
  z-index: 0;
  border-radius: var(--of-radius);
}}
.of-hero > * {{ position: relative; z-index: 1; }}

/* ===== Hero ===== */
.of-hero {{
  border: 1px solid var(--of-border);
  background: linear-gradient(160deg, var(--of-surface) 0%, var(--of-surface) 55%, var(--of-hero-glow) 135%);
  border-radius: var(--of-radius);
  padding: 1.3rem 1.4rem 1.35rem;
  margin-bottom: 1rem;
  box-shadow: 0 12px 32px -22px rgba(0,0,0,0.5);
}}
.of-hero__eyebrow {{
  font-size: 0.72rem;
  letter-spacing: 0.16em;
  text-transform: uppercase;
  color: var(--of-accent);
  font-weight: 620;
  margin: 0 0 0.4rem 0;
  display: flex;
  align-items: center;
  gap: 0.4rem;
}}
.of-hero__title {{
  font-size: clamp(1.5rem, 3.6vw, 2rem);
  font-weight: 700;
  line-height: 1.16;
  margin: 0;
  color: var(--of-text);
}}
.of-hero__subtitle {{
  color: var(--of-muted);
  margin: 0.5rem 0 0 0;
  font-size: 0.95rem;
  max-width: 66ch;
}}
.of-hero__meta {{
  display: flex;
  flex-wrap: wrap;
  gap: 0.4rem;
  margin-top: 0.95rem;
}}

/* ===== Status pill ===== */
.of-pill {{
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
  padding: 0.2rem 0.6rem;
  border-radius: 999px;
  border: 1px solid var(--of-border-strong);
  font-size: 0.76rem;
  font-weight: 580;
  line-height: 1.5;
  white-space: nowrap;
  color: var(--of-text);
  background: var(--of-surface-2);
}}
.of-pill--ok {{ background: var(--of-accent-soft); border-color: var(--of-pill-ok-border); color: var(--of-pill-ok-text); }}
.of-pill--warn {{ background: var(--of-warn-soft); border-color: var(--of-pill-warn-border); color: var(--of-pill-warn-text); }}
.of-pill--err {{ background: var(--of-err-soft); border-color: var(--of-pill-err-border); color: var(--of-pill-err-text); }}
.of-pill--info {{ background: var(--of-info-soft); border-color: var(--of-pill-info-border); color: var(--of-pill-info-text); }}
.of-pill--unknown {{ color: var(--of-muted); }}
.of-pill__dot {{ width: 0.42rem; height: 0.42rem; border-radius: 50%; background: currentColor; }}

/* ===== KPI card ===== */
.of-kpi {{
  border: 1px solid var(--of-border);
  background: var(--of-surface);
  border-radius: var(--of-radius);
  padding: 0.95rem 1rem 1rem;
  height: 100%;
  box-shadow: 0 6px 18px -18px rgba(0,0,0,0.4);
}}
.of-kpi__label {{
  font-size: 0.74rem;
  text-transform: uppercase;
  letter-spacing: 0.08em;
  color: var(--of-muted);
  margin: 0 0 0.32rem 0;
}}
.of-kpi__value {{
  font-size: 1.6rem;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  line-height: 1.15;
  margin: 0;
  color: var(--of-text);
  overflow-wrap: anywhere;
}}
.of-kpi__value--unknown {{ color: var(--of-muted); font-size: 1.15rem; font-weight: 560; }}
.of-kpi__detail {{ margin: 0.35rem 0 0 0; font-size: 0.8rem; color: var(--of-muted); }}

/* ===== Panel ===== */
.of-panel {{
  border: 1px solid var(--of-border);
  background: var(--of-surface);
  border-radius: var(--of-radius);
  padding: 1rem 1.05rem;
  margin: 0.25rem 0 1rem 0;
  box-shadow: 0 6px 18px -18px rgba(0,0,0,0.4);
}}
.of-panel__title {{ margin: 0 0 0.15rem 0; font-size: 1rem; font-weight: 650; color: var(--of-text); }}
.of-panel__body {{ margin: 0.4rem 0 0 0; color: var(--of-muted); font-size: 0.9rem; }}

/* ===== Definition rows ===== */
.of-defs {{ margin: 0; }}
.of-defs__row {{
  display: flex;
  justify-content: space-between;
  gap: 1rem;
  padding: 0.44rem 0;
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

/* ===== Shortcut cards ===== */
.of-links {{ display: grid; gap: 0.75rem; grid-template-columns: 1fr; }}
.of-link {{
  display: block;
  border: 1px solid var(--of-border);
  background: var(--of-surface);
  border-radius: var(--of-radius);
  padding: 0.95rem 1rem;
  text-decoration: none !important;
  transition: border-color 120ms ease, background 120ms ease;
}}
.of-link:hover {{ border-color: var(--of-accent); background: var(--of-hover-raise); }}
.of-link__title {{ color: var(--of-text); font-weight: 650; font-size: 0.98rem; display: flex; align-items: center; gap: 0.45rem; }}
.of-link__body {{ color: var(--of-muted); font-size: 0.85rem; margin-top: 0.2rem; }}
.of-link__meta {{ color: var(--of-accent); font-size: 0.8rem; margin-top: 0.5rem; }}

/* ===== Fixture card ===== */
.of-fixture {{
  border: 1px solid var(--of-border);
  background: var(--of-surface);
  border-radius: var(--of-radius);
  padding: 0.9rem 1rem;
  margin-bottom: 0.65rem;
  box-shadow: 0 6px 18px -18px rgba(0,0,0,0.4);
}}
.of-fixture__top {{
  display: flex;
  justify-content: space-between;
  gap: 0.75rem;
  flex-wrap: wrap;
  color: var(--of-muted);
  font-size: 0.76rem;
  text-transform: uppercase;
  letter-spacing: 0.06em;
}}
.of-fixture__teams {{
  display: flex;
  align-items: center;
  gap: 0.55rem;
  font-size: 1.02rem;
  font-weight: 650;
  margin: 0.45rem 0 0 0;
  color: var(--of-text);
  overflow-wrap: anywhere;
}}
.of-fixture__meta {{
  display: flex;
  flex-wrap: wrap;
  gap: 0.4rem;
  margin-top: 0.6rem;
}}
.of-fixture__foot {{
  display: flex;
  flex-wrap: wrap;
  gap: 0.9rem;
  margin-top: 0.6rem;
  color: var(--of-muted);
  font-size: 0.8rem;
}}
.of-fixture__action {{
  margin-top: 0.7rem;
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}}

/* Badge monogram: a fallback mark for a club with no hosted crest. */
.of-badge {{
  flex: 0 0 auto;
  width: 1.9rem;
  height: 1.9rem;
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 0.7rem;
  font-weight: 700;
  letter-spacing: 0.02em;
  border: 1px solid var(--of-border-strong);
  background: var(--of-surface-2);
  color: var(--of-muted);
  text-transform: uppercase;
}}
.of-badge--teams {{ font-size: 1.05rem; width: 2.2rem; height: 2.2rem; }}

/* ===== Probability bars ===== */
.of-probs {{ display: grid; grid-template-columns: repeat(3, minmax(0,1fr)); gap: 0.6rem; margin-top: 0.6rem; }}
.of-prob {{ border: 1px solid var(--of-border); background: var(--of-surface-2); border-radius: var(--of-radius-sm); padding: 0.55rem 0.6rem 0.7rem; }}
.of-prob__label {{ font-size: 0.74rem; text-transform: uppercase; letter-spacing: 0.06em; color: var(--of-muted); }}
.of-prob__value {{ font-size: 1.35rem; font-weight: 700; font-variant-numeric: tabular-nums; color: var(--of-text); margin-top: 0.1rem; }}
.of-prob__track {{ height: 0.42rem; background: var(--of-surface-2); border: 1px solid var(--of-border); border-radius: 999px; margin-top: 0.4rem; overflow: hidden; }}
.of-prob__fill {{ height: 100%; border-radius: 999px; background: var(--of-accent); }}
.of-prob__fill--home {{ background: var(--of-info); }}
.of-prob__fill--draw {{ background: var(--of-muted); }}
.of-prob__fill--away {{ background: var(--of-warn); }}

/* ===== Coverage matrix ===== */
.of-matrix {{ width: 100%; border-collapse: separate; border-spacing: 3px; font-size: 0.82rem; }}
.of-matrix th {{ font-weight: 560; color: var(--of-muted); text-align: left; padding: 0.2rem 0.4rem; }}
.of-matrix td.of-matrix__cell {{ padding: 0; text-align: center; border-radius: 7px; min-width: 2rem; height: 1.5rem; color: var(--of-text); font-variant-numeric: tabular-nums; }}
.of-matrix__ok {{ background: var(--of-accent-soft); color: var(--of-pill-ok-text); border: 1px solid var(--of-pill-ok-border); }}
.of-matrix__partial {{ background: var(--of-warn-soft); color: var(--of-pill-warn-text); border: 1px solid var(--of-pill-warn-border); }}
.of-matrix__missing {{ background: var(--of-err-soft); color: var(--of-pill-err-text); border: 1px solid var(--of-pill-err-border); }}
.of-matrix__none {{ background: transparent; color: var(--of-muted); }}

/* ===== Status cards ===== */
.of-status-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 0.75rem; }}
.of-status {{
  border: 1px solid var(--of-border);
  background: var(--of-surface);
  border-radius: var(--of-radius);
  padding: 0.85rem 0.95rem;
  box-shadow: 0 6px 18px -18px rgba(0,0,0,0.4);
}}
.of-status__label {{ font-size: 0.74rem; text-transform: uppercase; letter-spacing: 0.07em; color: var(--of-muted); display: flex; align-items: center; gap: 0.45rem; }}
.of-status__value {{ font-size: 1.05rem; font-weight: 650; margin-top: 0.35rem; color: var(--of-text); display: flex; align-items: center; flex-wrap: wrap; }}
.of-status__detail {{ font-size: 0.8rem; color: var(--of-muted); margin-top: 0.25rem; overflow-wrap: anywhere; }}

/* ===== Timeline ===== */
.of-timeline {{ position: relative; margin: 0.4rem 0 0.6rem; padding-left: 1.3rem; }}
.of-timeline::before {{ content: ""; position: absolute; left: 0.36rem; top: 0.25rem; bottom: 0.25rem; width: 2px; background: var(--of-border-strong); }}
.of-timeline__step {{ position: relative; padding: 0.3rem 0 0.85rem; }}
.of-timeline__step::before {{
  content: "";
  position: absolute; left: -1.3rem; top: 0.6rem;
  width: 0.66rem; height: 0.66rem; border-radius: 50%;
  background: var(--of-surface-2); border: 2px solid var(--of-accent);
}}
.of-timeline__step--muted::before {{ border-color: var(--of-border-strong); }}
.of-timeline__title {{ font-weight: 620; font-size: 0.95rem; color: var(--of-text); }}
.of-timeline__meta {{ font-size: 0.8rem; color: var(--of-muted); margin-top: 0.12rem; }}

/* ===== Provenance ===== */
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
.of-brand {{
  display: flex;
  align-items: center;
  gap: 0.5rem;
  font-weight: 700;
  font-size: 1.05rem;
  letter-spacing: -0.01em;
  color: var(--of-text);
  padding: 0.35rem 0 0.55rem;
}}
.of-brand svg {{ color: var(--of-accent); }}
.of-note {{
  border-left: 3px solid var(--of-border-strong);
  padding: 0.55rem 0.8rem;
  margin: 0.6rem 0;
  background: var(--of-surface);
  border-radius: 0 var(--of-radius-sm) var(--of-radius-sm) 0;
  font-size: 0.88rem;
  color: var(--of-text);
}}
.of-note--info {{ border-left-color: var(--of-info); }}
.of-note--warn {{ border-left-color: var(--of-warn); }}
.of-note--err {{ border-left-color: var(--of-err); }}
.of-note--ok {{ border-left-color: var(--of-accent); }}

/* ===== Streamlit widgets ===== */
[data-testid="stMetric"] {{
  border: 1px solid var(--of-border);
  background: var(--of-surface);
  border-radius: var(--of-radius);
  padding: 0.85rem 0.95rem;
}}
[data-testid="stMetricValue"] {{ font-size: 1.5rem; font-variant-numeric: tabular-nums; color: var(--of-text); }}
[data-testid="stMetricLabel"] {{ color: var(--of-muted); }}

.stButton > button,
[data-testid="stBaseButton-secondary"],
[data-testid="stBaseButton-secondaryFormSubmit"],
button[kind="secondary"],
button[kind="secondaryFormSubmit"] {{
  border-radius: var(--of-radius-sm);
  border: 1px solid var(--of-border-strong);
  background: var(--of-surface-2);
  color: var(--of-text);
  font-weight: 560;
  min-height: 2.5rem;
}}
.stButton > button:hover,
button[kind="secondary"]:hover,
button[kind="secondaryFormSubmit"]:hover {{ border-color: var(--of-accent); color: var(--of-text); }}
[data-testid="stBaseButton-primary"],
[data-testid="stBaseButton-primaryFormSubmit"],
button[kind="primary"],
button[kind="primaryFormSubmit"] {{
  border-radius: var(--of-radius-sm);
  border: 1px solid var(--of-accent);
  background: var(--of-accent);
  min-height: 2.5rem;
  font-weight: 600;
}}
[data-testid="stBaseButton-primary"] p,
[data-testid="stBaseButton-primaryFormSubmit"] p,
button[kind="primary"] p,
button[kind="primaryFormSubmit"] p {{ color: var(--of-bg) !important; }}

[data-baseweb="tab-list"] {{ gap: 0.25rem; overflow-x: auto; scrollbar-width: none; }}
[data-baseweb="tab-list"]::-webkit-scrollbar {{ display: none; }}
[data-baseweb="tab"] {{ border-radius: 999px; padding: 0.35rem 0.85rem; font-weight: 560; color: var(--of-text); }}
[data-baseweb="tab"][aria-selected="true"] {{ background: var(--of-accent-soft); color: var(--of-text); }}

[data-testid="stExpander"] details {{ border: 1px solid var(--of-border); border-radius: var(--of-radius); background: var(--of-surface); }}
[data-testid="stExpander"] summary {{ color: var(--of-text); background: var(--of-surface); }}
[data-testid="stIconMaterial"] {{ color: var(--of-muted) !important; }}
[data-testid="stSidebar"] a, [data-testid="stSidebarNavLink"] {{ color: var(--of-text); }}
[data-testid="stDataFrame"], [data-testid="stTable"] > div {{
  border: 1px solid var(--of-border);
  border-radius: var(--of-radius);
  background: var(--of-surface);
}}
[data-testid="stCaptionContainer"] {{ color: var(--of-muted); }}

[data-testid="stSidebar"] {{
  background: var(--of-surface);
  border-right: 1px solid var(--of-border);
}}
[data-testid="stSidebarNav"] {{ padding-top: 0.4rem; }}

input, textarea {{
  color: var(--of-text) !important;
  background-color: var(--of-surface) !important;
  border-radius: var(--of-radius-sm) !important;
}}

/* Streamlit paints these from its configured base theme, which is dark and
   cannot be flipped per session; the tokens restate the surface, the text and
   the severity accent for whichever theme build_css rendered. */
[data-testid="stAlertContainer"] {{
  --of-alert: var(--of-border-strong);
  --of-alert-bg: var(--of-surface-2);
  background: var(--of-alert-bg) !important;
  color: var(--of-text) !important;
  border: 1px solid var(--of-border);
  border-left: 3px solid var(--of-alert);
  border-radius: var(--of-radius-sm);
}}
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentInfo"]) {{ --of-alert: var(--of-info); --of-alert-bg: var(--of-info-soft); }}
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentWarning"]) {{ --of-alert: var(--of-warn); --of-alert-bg: var(--of-warn-soft); }}
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentError"]) {{ --of-alert: var(--of-err); --of-alert-bg: var(--of-err-soft); }}
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentSuccess"]) {{ --of-alert: var(--of-accent); --of-alert-bg: var(--of-accent-soft); }}

/* 1.69 draws a select from a wrapper div, not [data-baseweb="select"]: without
   this the box keeps the dark base surface around a token-coloured input. */
[data-testid="stSelectbox"] div:has(> input),
[data-testid="stMultiSelect"] div[role="group"],
[data-testid="stDateInputField"] {{
  background-color: var(--of-surface) !important;
  color: var(--of-text) !important;
  border-color: var(--of-border-strong) !important;
  border-radius: var(--of-radius-sm) !important;
}}
/* The date field renders its placeholder as segment spans, not an input value. */
[data-testid="stDateInputField"] span {{ color: var(--of-muted) !important; }}
[data-testid="stSelectbox"] button,
[data-testid="stSelectbox"] input,
[data-testid="stMultiSelect"] button,
[data-testid="stMultiSelect"] input,
[data-testid="stDateInput"] button,
[data-testid="stDateInput"] input {{ color: var(--of-text) !important; }}
[data-testid="stSelectboxVirtualDropdown"],
[data-testid="stMultiSelectVirtualDropdown"],
[data-testid="stMultiSelectDropdown"],
[data-testid="stDateInputCalendar"] {{
  background-color: var(--of-surface) !important;
  color: var(--of-text) !important;
}}
[data-testid="stSelectboxVirtualDropdown"] div,
[data-testid="stMultiSelectVirtualDropdown"] div,
[data-testid="stMultiSelectDropdown"] div {{ color: var(--of-text) !important; }}

/* ===== Mobile dock ===== */
.of-dock {{
  position: fixed;
  left: 0; right: 0; bottom: 0;
  height: 3.75rem;
  z-index: 1000;
  display: none;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  background: var(--of-surface);
  border-top: 1px solid var(--of-border-strong);
  padding-bottom: env(safe-area-inset-bottom, 0px);
  box-shadow: 0 -12px 26px -20px rgba(0,0,0,0.5);
}}
.of-dock__item {{
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 0.14rem;
  color: var(--of-muted);
  text-decoration: none !important;
  font-size: 0.66rem;
  font-weight: 560;
}}
.of-dock__item--active {{ color: var(--of-accent); }}
.of-dock__item svg {{ width: 1.35rem; height: 1.35rem; }}
.of-dock__wrap {{
  position: relative;
  display: flex;
  align-items: stretch;
  justify-content: center;
}}
.of-dock__wrap > summary {{ list-style: none; cursor: pointer; }}
.of-dock__wrap > summary::-webkit-details-marker {{ display: none; }}
.of-dock__sheet {{
  position: fixed;
  left: 0; right: 0; bottom: 3.75rem;
  z-index: 999;
  display: none;
  background: var(--of-surface);
  border-top: 1px solid var(--of-border-strong);
  border-radius: var(--of-radius) var(--of-radius) 0 0;
  padding: 0.85rem 1rem calc(0.85rem + env(safe-area-inset-bottom, 0px));
  box-shadow: 0 -16px 32px -22px rgba(0,0,0,0.6);
}}
.of-dock__wrap[open] .of-dock__sheet {{ display: grid; grid-template-columns: repeat(2, minmax(0,1fr)); gap: 0.5rem; }}
.of-dock__more {{
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 0.5rem;
  border: none;
  background: transparent;
  border-radius: var(--of-radius-sm);
  color: var(--of-text);
  text-decoration: none !important;
  font-size: 0.88rem;
  font-weight: 560;
  min-height: 100%;
}}
.of-dock__more svg {{ width: 1.1rem; height: 1.1rem; }}
.of-dock__more--active {{ color: var(--of-accent); }}

/* ===== Accessibility ===== */
a:focus-visible, button:focus-visible, [data-baseweb="tab"]:focus-visible,
input:focus-visible, summary:focus-visible, [tabindex]:focus-visible {{
  outline: 2px solid var(--of-accent);
  outline-offset: 2px;
}}
.of-skip, a.of-skip {{
  position: absolute;
  left: -9999px;
  top: 0;
  background: var(--of-accent);
  color: var(--of-bg);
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

/* Phones: dock visible, sidebar behind the hamburger, full-width layout. */
@media (max-width: 767px) {{
  .of-dock {{ display: grid; }}
  .block-container, [data-testid="stMainBlockContainer"] {{
    padding-left: 0.95rem;
    padding-right: 0.95rem;
    padding-bottom: 6.5rem;
    max-width: none;
  }}
  [data-testid="stHorizontalBlock"] {{ flex-wrap: wrap; gap: 0.6rem; }}
  [data-testid="stColumn"] {{ flex: 1 1 100%; width: 100%; min-width: 100%; }}
  .of-hero {{ padding: 1.15rem 1rem; }}
  .of-hero__title {{ font-size: 1.45rem; }}
  .of-kpi__value {{ font-size: 1.4rem; }}
  .of-defs__row {{ flex-direction: column; gap: 0.15rem; }}
  .of-defs__value {{ text-align: left; }}
  .of-probs {{ grid-template-columns: 1fr; }}
  .of-status-grid {{ grid-template-columns: 1fr; }}
}}

/* Tablets and up: hide the dock and let the sidebar lead. */
@media (min-width: 768px) {{
  .of-dock, .of-dock__sheet {{ display: none !important; }}
}}

/* ===== Wayfinding: breadcrumbs and workspace hints ===== */
.of-crumbs {{
  display: flex; flex-wrap: wrap; align-items: center; gap: 0.35rem;
  margin: 0 0 0.65rem 0; font-size: 0.78rem; color: var(--of-muted);
}}
.of-crumbs a, .stApp .of-crumbs a {{ color: var(--of-muted); text-decoration: none; }}
.of-crumbs a:hover, .stApp .of-crumbs a:hover,
.of-crumbs a:focus-visible, .stApp .of-crumbs a:focus-visible {{ color: var(--of-accent); text-decoration: underline; }}
.of-crumbs [aria-current="page"] {{ color: var(--of-text); font-weight: 600; }}
.of-crumbs__sep {{ opacity: 0.55; }}

/* ===== Data-state badges: the word is the meaning ===== */
.of-state {{
  display: inline-flex; align-items: center; gap: 0.35rem;
  padding: 0.14rem 0.5rem; border-radius: 999px; font-size: 0.72rem;
  font-weight: 600; border: 1px solid var(--of-border); color: var(--of-muted);
  background: var(--of-surface-2);
}}
.of-state::before {{ content: ""; width: 0.42rem; height: 0.42rem; border-radius: 50%; background: currentColor; }}
.of-state--available {{ color: var(--of-accent); border-color: var(--of-pill-ok-border); }}
.of-state--partial {{ color: var(--of-warn); border-color: var(--of-pill-warn-border); }}
.of-state--missing {{ color: var(--of-warn); border-color: var(--of-pill-warn-border); }}
.of-state--unknown {{ color: var(--of-muted); border-color: var(--of-border-strong); }}
.of-state--unavailable {{ color: var(--of-info); border-color: var(--of-pill-info-border); }}
.of-state--verified_zero {{ color: var(--of-info); border-color: var(--of-pill-info-border); }}
.of-state--conflicting {{ color: var(--of-err); border-color: var(--of-pill-err-border); }}
.of-state--stale {{ color: var(--of-warn); border-color: var(--of-pill-warn-border); }}

/* ===== Matchday header ===== */
.of-matchday {{
  position: relative; overflow: hidden; border-radius: 18px; padding: 1.15rem 1.2rem;
  border: 1px solid var(--of-border); background: var(--of-surface);
}}
.of-matchday::after {{
  content: ""; position: absolute; inset: 0; pointer-events: none;
  background-image: repeating-linear-gradient(90deg, var(--of-pitch-line) 0 2px, transparent 2px 72px);
  mask-image: linear-gradient(90deg, transparent, #000 18%, #000 82%, transparent);
}}
.of-matchday__eyebrow {{ font-size: 0.72rem; letter-spacing: 0.12em; text-transform: uppercase; color: var(--of-muted); }}
.of-matchday__title {{ margin: 0.15rem 0 0.1rem 0; font-size: 1.25rem; font-weight: 700; }}
.of-matchday__meta {{ color: var(--of-muted); font-size: 0.86rem; }}
.of-matchday__pills {{ display: flex; flex-wrap: wrap; gap: 0.35rem; margin-top: 0.55rem; }}

/* ===== Form strips and scorelines ===== */
.of-formstrip {{ display: inline-flex; gap: 0.25rem; align-items: center; }}
.of-formstrip__item {{
  width: 1.45rem; height: 1.45rem; border-radius: 7px; display: inline-flex;
  align-items: center; justify-content: center; font-size: 0.72rem; font-weight: 700;
  border: 1px solid var(--of-border); color: var(--of-muted);
}}
.of-formstrip__item--w {{ color: var(--of-pill-ok-text); background: var(--of-accent-soft); border-color: var(--of-pill-ok-border); }}
.of-formstrip__item--d {{ color: var(--of-pill-warn-text); background: var(--of-warn-soft); border-color: var(--of-pill-warn-border); }}
.of-formstrip__item--l {{ color: var(--of-pill-err-text); background: var(--of-err-soft); border-color: var(--of-pill-err-border); }}
.of-scoreline {{ display: inline-flex; align-items: baseline; gap: 0.45rem; font-variant-numeric: tabular-nums; }}
.of-scoreline__value {{ font-size: 1.4rem; font-weight: 750; }}
.of-scoreline__dash {{ color: var(--of-muted); }}

/* ===== Comparison rows and mini trends ===== */
.of-compare {{ display: grid; grid-template-columns: 1fr auto 1fr; gap: 0.5rem; align-items: center; padding: 0.4rem 0; border-bottom: 1px solid var(--of-border); }}
.of-compare:last-child {{ border-bottom: 0; }}
.of-compare__label {{ grid-column: 1 / -1; font-size: 0.76rem; color: var(--of-muted); }}
.of-compare__value {{ font-weight: 650; font-variant-numeric: tabular-nums; }}
.of-compare__value--away {{ text-align: right; }}
.of-compare__bar {{ height: 0.4rem; border-radius: 999px; background: var(--of-surface-2); display: flex; overflow: hidden; width: 100%; }}
.of-compare__bar span:first-child {{ background: var(--of-accent); }}
.of-compare__bar span:last-child {{ background: var(--of-info); }}
.of-trend {{ display: inline-block; vertical-align: middle; }}
.of-trend svg {{ display: block; }}
.of-heat {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); gap: 0.4rem; }}
.of-heat__cell {{ border: 1px solid var(--of-border); border-radius: 10px; padding: 0.45rem 0.55rem; background: var(--of-surface); }}
.of-heat__label {{ font-size: 0.72rem; color: var(--of-muted); display: block; }}
.of-heat__value {{ font-weight: 700; font-variant-numeric: tabular-nums; }}

/* ===== Formation pitch ===== */
.of-pitch {{ margin: 0 0 10px; }}
.of-pitch svg {{ width: 100%; max-width: 320px; height: auto; background: var(--of-surface-2); border-radius: 10px; }}
.of-pitch__line {{ fill: none; stroke: var(--of-pitch-line); stroke-width: 0.6; }}
.of-pitch__dot circle {{ fill: var(--of-accent); }}
.of-pitch figcaption {{ color: var(--of-muted); font-size: 12px; padding-top: 4px; }}

/* ===== Search box and recent chips ===== */
.of-search-hint {{ font-size: 0.72rem; color: var(--of-muted); margin-top: 0.2rem; }}
.of-chips {{ display: flex; flex-wrap: wrap; gap: 0.35rem; }}
.of-chip, a.of-chip {{
  display: inline-flex; align-items: center; gap: 0.3rem; padding: 0.25rem 0.55rem;
  border-radius: 999px; border: 1px solid var(--of-border); color: var(--of-text);
  text-decoration: none; font-size: 0.8rem; background: var(--of-surface);
}}
.of-chip:hover, .of-chip:focus-visible {{ border-color: var(--of-border-strong); background: var(--of-hover-raise); }}
.of-chip--muted, a.of-chip--muted {{ color: var(--of-muted); }}

/* ===== Restrained interaction and motion ===== */
a:focus-visible, button:focus-visible, summary:focus-visible,
[role="button"]:focus-visible, input:focus-visible, select:focus-visible {{
  outline: 2px solid var(--of-accent); outline-offset: 2px; border-radius: 6px;
}}
.of-fixture-card, .of-link, .of-heat__cell, .of-status-card {{
  transition: border-color 140ms ease, background-color 140ms ease, transform 140ms ease;
}}
.of-fixture-card:hover, .of-link:hover {{ border-color: var(--of-border-strong); }}
@media (hover: hover) {{
  .of-fixture-card:hover, .of-link:hover {{ transform: translateY(-1px); }}
}}
@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{
    animation-duration: 0.001ms !important; animation-iteration-count: 1 !important;
    transition-duration: 0.001ms !important; scroll-behavior: auto !important;
  }}
}}
"""


def esc(value: object) -> str:
    """Escape a value for HTML, including quotes, and keep ``None`` visible."""
    if value is None:
        return "—"
    return escape(str(value), quote=True)


def icon(name: str, *, size: int = 18, aria_label: str | None = None) -> str:
    """An inline SVG icon; no network dependency, never an emoji."""
    path = _ICONS.get(name, _ICONS["more"])
    label = f' role="img" aria-label="{esc(aria_label)}"' if aria_label else ' aria-hidden="true"'
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
        f'stroke="currentColor" stroke-width="1.9" stroke-linecap="round" '
        f'stroke-linejoin="round"{label}>{path}</svg>'
    )


def _theme_for(st) -> str:
    """The active theme key from session state, defaulting to Stadium Night."""
    choice = getattr(st, "session_state", {}).get("of_theme_choice", THEME_LABEL_NIGHT)
    return THEME_DAY if choice == THEME_LABEL_DAY else THEME_NIGHT


def inject(
    st,
    *,
    active: str = "",
    page_key: str | None = None,
    sidebar_theme: bool = True,
) -> None:
    """Render stylesheet, theme switcher, global search, dock and skip link.

    ``active`` names the current dock item so a reader on a phone always sees
    where they are. ``page_key`` names the navigation-registry entry; it is
    recorded as a recently visited destination and defaults to the dock key.

    ``sidebar_theme`` is False on the Settings page, which renders its own theme
    selector under the same ``of_theme_choice`` key: Streamlit forbids two widgets
    binding the same key in one run, so the sidebar must not draw a second one.
    """
    if sidebar_theme:
        _theme_toggle(st)
    else:
        _brand_only(st)
    theme = _theme_for(st)
    st.html(f"<style>{build_css(theme)}</style>")
    st.html(_dock(active=active, theme=theme))
    st.html('<a class="of-skip" href="#main">Skip to content</a>')
    key = page_key or _ACTIVE_TO_PAGE_KEY.get(active) or active
    if key:
        record_destination(st, key)
    _search_box(st)
    _build_caption(st)


def _build_caption(st) -> None:
    """The running build in the sidebar: what to quote when reporting a problem.

    The content footer in ``app.py`` is skipped when a page halts early, so the
    sidebar carries the identity on every page.
    """
    try:
        with st.sidebar:
            st.caption(BUILD_TAG)
    except Exception:
        return


def _search_box(st) -> None:
    """A global search entry point on every page.

    A link rather than a text field: the Prediction Lab deliberately has no
    free-text inputs in its sidebar (a path box there was a security finding), and
    the search page owns the one input. The link still reaches every page, fixture,
    team, competition and stored prediction.
    """
    try:
        with st.sidebar:
            st.page_link(SEARCH_PAGE, label="Search everything", icon=":material/search:")
    except Exception:
        # A harness without a navigation context must not break the page shell.
        return


def _brand_only(st) -> None:
    """The compact brand mark, without the theme radio."""
    try:
        st.sidebar.markdown(
            '<div class="of-brand">' + icon("shield", size=18) + '<span>OpenFooty</span></div>',
            unsafe_allow_html=True,
        )
    except Exception:
        # A harness without a sidebar must not break the page shell.
        pass


def _theme_toggle(st) -> None:
    """The Appearance selector and a compact brand mark, one per page."""
    try:
        _brand_only(st)
        st.sidebar.radio(
            "Theme",
            (THEME_LABEL_NIGHT, THEME_LABEL_DAY),
            horizontal=True,
            key="of_theme_choice",
            help="Stadium Night is the default; Daylight gives a light canvas.",
        )
    except Exception:
        # A harness without a sidebar must not break the page shell.
        pass


_ICONS["comparison"] = _ICONS["compare"]

_DOCK_ITEMS = (
    ("home", "Home", "/"),
    ("fixtures", "Fixtures", "/Upcoming_Fixtures"),
    ("lab", "Lab", "/Prediction_Lab"),
)
# Secondary destinations come from the navigation registry, so a new page cannot
# be missing from the phone's "More" sheet.
_DOCK_MORE = dock_more_items()


def _dock(active: str, theme: str) -> str:
    items = []
    for key, label, href in _DOCK_ITEMS:
        cls = "of-dock__item of-dock__item--active" if active == key else "of-dock__item"
        items.append(
            f'<a class="{cls}" href="{href}">{icon(key, size=22)}<span>{label}</span></a>'
        )
    more_keys = {key for key, _label, _href in _DOCK_MORE}
    more_cls = "of-dock__more of-dock__more--active" if active in more_keys else "of-dock__more"
    sheet_items = "".join(
        f'<a class="of-dock__more" href="{href}">{icon(key, size=18)}{label}</a>'
        for key, label, href in _DOCK_MORE
    )
    # A <details> element toggles the sheet without JavaScript: Streamlit does
    # not execute inline scripts from st.html, so the dock stays dependency-free.
    more = (
        f'<details class="of-dock__wrap" id="of-dock-more">'
        f'<summary class="{more_cls}">{icon("more", size=20)}<span>More</span></summary>'
        f'<div class="of-dock__sheet">{sheet_items}</div></details>'
    )
    return (
        '<nav id="of-dock" class="of-dock" aria-label="Primary">'
        + "".join(items)
        + more
        + "</nav>"
    )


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
        parts.append(f'<p class="of-hero__eyebrow">{icon("shield", size=13)} {esc(eyebrow)}</p>')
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


def link_card(href: str, title: str, body: str = "", *, meta: str = "", icon_name: str = "") -> str:
    """A shortcut rendered as a real anchor, so it works without a page registry."""
    meta_html = f'<div class="of-link__meta">{esc(meta)}</div>' if meta else ""
    body_html = f'<div class="of-link__body">{esc(body)}</div>' if body else ""
    icon_html = icon(icon_name, size=18) if icon_name else ""
    return (
        f'<a class="of-link" href="{esc(href)}">'
        f'<div class="of-link__title">{icon_html}{esc(title)}</div>{body_html}{meta_html}</a>'
    )


def link_grid(cards: Iterable[str]) -> str:
    return '<div class="of-links">' + "".join(cards) + "</div>"


def note(text: str, level: str = "info") -> str:
    """An inline note; ``level`` colours the rule, the text states the meaning."""
    css_level = level if level in {"info", "warn", "err", "ok"} else "info"
    return f'<div class="of-note of-note--{css_level}">{esc(text)}</div>'


def badge(initials: str, *, large: bool = False) -> str:
    """A monogram badge for a club with no hosted crest; never a fake crest."""
    cls = "of-badge of-badge--teams" if large else "of-badge"
    cleaned = "".join(ch for ch in str(initials or "") if ch.isalnum())[:3].upper()
    if not cleaned:
        cleaned = "·"
    return f'<span class="{cls}" aria-hidden="true">{esc(cleaned)}</span>'


def fixture_card(
    *,
    home: object,
    away: object,
    competition: object,
    kickoff: object,
    pills: Iterable[str] = (),
    facts: Iterable[str] = (),
    action: str = "",
    home_badge: str = "",
    away_badge: str = "",
) -> str:
    """A fixture as a card: teams first, then the facts that decide readiness."""
    collected = list(pills)
    facts_html = "".join(f"<span>{esc(fact)}</span>" for fact in facts)
    home_mark = badge(home_badge) if home_badge else ""
    away_mark = badge(away_badge) if away_badge else ""
    teams = (
        f'<p class="of-fixture__teams">{home_mark}<span>{esc(home)}</span>'
        f'<span class="of-muted">vs</span><span>{esc(away)}</span>{away_mark}</p>'
    )
    return (
        '<div class="of-fixture">'
        f'<div class="of-fixture__top"><span>{esc(competition)}</span>'
        f"<span>{esc(kickoff)}</span></div>"
        f"{teams}"
        f'<div class="of-fixture__meta">{"".join(collected)}</div>'
        f'<div class="of-fixture__foot">{facts_html}</div>'
        f'<div class="of-fixture__action">{action}</div>'
        "</div>"
    )


def probability_bars(*, home: float, draw: float, away: float) -> str:
    """Home/draw/away probabilities as bars, normalised to their sum."""
    labels = ("Home", "Draw", "Away")
    values = [home, draw, away]
    total = sum(max(v, 0.0) for v in values) or 1.0
    parts = []
    for label, value, tone in zip(labels, values, ("home", "draw", "away")):
        pct = 100.0 * max(value, 0.0) / total
        parts.append(
            f'<div class="of-prob"><div class="of-prob__label">{label}</div>'
            f'<div class="of-prob__value">{value * 100:.1f}%</div>'
            f'<div class="of-prob__track"><div class="of-prob__fill of-prob__fill--{tone}" '
            f'style="width:{pct:.1f}%"></div></div></div>'
        )
    return '<div class="of-probs">' + "".join(parts) + "</div>"


def status_card(label: str, value: str, state: str = "unknown", detail: str = "") -> str:
    """A system-health card: label, value, a colour and a one-line detail."""
    css_state = state if state in STATES else "unknown"
    inner = esc(value)
    detail_html = f'<div class="of-status__detail">{esc(detail)}</div>' if detail else ""
    return (
        f'<div class="of-status">'
        f'<div class="of-status__label">{icon("chart", size=14)}{esc(label)}</div>'
        f'<div class="of-status__value"><span>{inner}</span>'
        f'<span class="of-pill of-pill--{css_state}"><span class="of-pill__dot" aria-hidden="true"></span>{esc(state)}</span></div>'
        f"{detail_html}</div>"
    )


def status_card_grid(cards: Iterable[str]) -> str:
    return '<div class="of-status-grid">' + "".join(cards) + "</div>"


def matrix_cell(display: str, state: str) -> str:
    """One coverage-matrix cell; ``state`` is one of ok/partial/missing/none."""
    safe_state = state if state in {"ok", "partial", "missing", "none"} else "none"
    return f'<td class="of-matrix__cell of-matrix__{safe_state}">{esc(display)}</td>'


def coverage_table(rows: Iterable[Mapping[str, object]]) -> str:
    """A coverage matrix from ``ui_shared.fixture_coverage`` rows."""
    header = (
        '<thead><tr><th scope="col">Evidence</th><th scope="col">Present</th>'
        '<th scope="col">Missing</th><th scope="col">Share</th></tr></thead>'
    )
    body_rows = []
    for row in rows:
        state = str(row.get("state") or "missing")
        share = row.get("share")
        share_text = f"{float(share) * 100:.0f}%" if isinstance(share, (int, float)) else "—"
        body_rows.append(
            "<tr>"
            f'<td style="padding:0.2rem 0.4rem;color:var(--of-text)">{esc(row.get("pillar") or "")}</td>'
            + matrix_cell(str(row.get("present") or 0), state)
            + matrix_cell(str(row.get("missing") or 0), "missing" if int(row.get("missing") or 0) else "none")
            + matrix_cell(share_text, "none")
            + "</tr>"
        )
    return f'<table class="of-matrix">{header}<tbody>{"".join(body_rows)}</tbody></table>'


def timeline_step(title: str, meta: str = "", muted: bool = False) -> str:
    cls = "of-timeline__step of-timeline__step--muted" if muted else "of-timeline__step"
    meta_html = f'<div class="of-timeline__meta">{esc(meta)}</div>' if meta else ""
    return f'<div class="{cls}"><div class="of-timeline__title">{esc(title)}</div>{meta_html}</div>'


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

# ===== Wayfinding and football graphics =====

def breadcrumbs(trail: Iterable[tuple[str, str | None]]) -> str:
    """A breadcrumb trail; a ``None`` href marks the current page.

    Rendered as a real ``nav`` with ``aria-current`` so a screen reader announces
    where the reader is, not only what the page is called.
    """
    parts = []
    for index, (label, href) in enumerate(trail):
        last = index == len(trail) - 1
        if last or href is None:
            parts.append(f'<span aria-current="page">{esc(label)}</span>')
        else:
            parts.append(f'<a href="{esc(href)}">{esc(label)}</a>')
    if not parts:
        return ""
    separator = '<span class="of-crumbs__sep" aria-hidden="true">/</span>'
    return f'<nav class="of-crumbs" aria-label="Breadcrumb">{separator.join(parts)}</nav>'


def state_pill(label: str, state: str = "unknown") -> str:
    """A data-state badge; ``state`` is one of ``ui_data_state.STATES``."""
    return f'<span class="of-state of-state--{esc(state)}">{esc(label)}</span>'


def matchday_header(title: str, meta: str = "", *, eyebrow: str = "Matchday", pills: Iterable[str] = ()) -> str:
    pill_list = list(pills)
    pills_html = (
        f'<div class="of-matchday__pills">{"".join(pill_list)}</div>' if pill_list else ""
    )
    return (
        '<div class="of-matchday">'
        f'<span class="of-matchday__eyebrow">{esc(eyebrow)}</span>'
        f'<div class="of-matchday__title">{esc(title)}</div>'
        f'<div class="of-matchday__meta">{esc(meta)}</div>'
        f"{pills_html}</div>"
    )


_FORM_LETTERS = {"win": ("W", "w"), "draw": ("D", "d"), "loss": ("L", "l")}


def form_strip(outcomes: Iterable[str], *, label: str = "Recent form") -> str:
    """A W/D/L strip, newest first. Unknown outcomes are shown as ``?``.

    The strip is text, not colour alone: the letter is the meaning and the
    colour only reinforces it.
    """
    items = []
    for outcome in outcomes:
        key = str(outcome or "").casefold()
        if key in _FORM_LETTERS:
            letter, modifier = _FORM_LETTERS[key]
            word = {"W": "Won", "D": "Drew", "L": "Lost"}[letter]
            items.append(
                f'<span class="of-formstrip__item of-formstrip__item--{modifier}" '
                f'aria-label="{word}">{letter}</span>'
            )
        else:
            items.append(
                '<span class="of-formstrip__item" aria-label="Unknown result">?</span>'
            )
    if not items:
        return ""
    return f'<span class="of-formstrip" role="img" aria-label="{esc(label)}">{"".join(items)}</span>'


def scoreline(home_score: object, away_score: object) -> str:
    """A verified scoreline, or dashes when a result is not verified."""
    def _value(value: object) -> str:
        if value is None or value == "":
            return '<span class="of-scoreline__dash">–</span>'
        return f'<span class="of-scoreline__value">{esc(value)}</span>'

    return f'<span class="of-scoreline">{_value(home_score)}<span aria-hidden="true">–</span>{_value(away_score)}</span>'


def compare_row(label: str, home_value: object, away_value: object, *, home_numeric: float | None = None,
                away_numeric: float | None = None, unknown: bool = False) -> str:
    """One labelled home/away comparison row with an optional proportion bar."""
    if unknown:
        body = '<span class="of-muted">not exposed</span>'
    else:
        body = (
            f'<span class="of-compare__value">{esc(home_value)}</span>'
            f'<span class="of-compare__value of-compare__value--away">{esc(away_value)}</span>'
        )
    bar = ""
    if home_numeric is not None and away_numeric is not None and (home_numeric + away_numeric) > 0:
        total = float(home_numeric) + float(away_numeric)
        left = max(0.0, min(100.0, 100.0 * float(home_numeric) / total))
        bar = (
            '<div class="of-compare__bar" aria-hidden="true">'
            f'<span style="width:{left:.1f}%"></span>'
            f'<span style="width:{100 - left:.1f}%"></span></div>'
        )
    return (
        '<div class="of-compare">'
        f'<span class="of-compare__label">{esc(label)}</span>'
        f'{body}{bar}</div>'
    )


def mini_trend(values: Iterable[object], *, label: str = "Trend", width: int = 96, height: int = 26) -> str:
    """A small inline SVG trend line; empty when fewer than two numbers exist."""
    numbers: list[float] = []
    for value in values:
        try:
            numbers.append(float(value))
        except (TypeError, ValueError):
            continue
    if len(numbers) < 2:
        return ""
    low, high = min(numbers), max(numbers)
    span = high - low or 1.0
    step = width / (len(numbers) - 1)
    points = " ".join(
        f"{index * step:.1f},{height - 2 - (number - low) / span * (height - 4):.1f}"
        for index, number in enumerate(numbers)
    )
    return (
        f'<span class="of-trend" role="img" aria-label="{esc(label)}">'
        f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        'fill="none" aria-hidden="true">'
        f'<polyline points="{points}" stroke="currentColor" stroke-width="1.8" '
        'stroke-linecap="round" stroke-linejoin="round" opacity="0.9"/>'
        "</svg></span>"
    )


def heatmap(cells: Iterable[Mapping[str, object]]) -> str:
    """Compact coverage cells: label, value and a data-state modifier."""
    parts = []
    for cell in cells:
        state = esc(cell.get("state") or "unknown")
        parts.append(
            f'<div class="of-heat__cell of-state--{state}">'
            f'<span class="of-heat__label">{esc(cell.get("label"))}</span>'
            f'<span class="of-heat__value">{esc(cell.get("value"))}</span></div>'
        )
    return f'<div class="of-heat">{"".join(parts)}</div>'


def formation_pitch(formation: Mapping[str, object] | None, *, label: str = "Formation") -> str:
    """A pitch with the stored positions; empty when the profile has none.

    Only explicit positions are drawn. A formation name without positions is text,
    not a graphic, because a guessed shape would be a claim the profile never made.
    """
    if not isinstance(formation, Mapping):
        return ""
    positions = [p for p in (formation.get("positions") or []) if isinstance(p, Mapping)]
    if not positions:
        return ""
    name = esc(formation.get("formation"))
    dots = []
    for position in positions:
        try:
            x = 4.0 + 92.0 * float(position.get("x"))
            y = 4.0 + 56.0 * float(position.get("y"))
        except (TypeError, ValueError):
            continue
        dots.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.1"><title>{esc(position.get("label"))}</title></circle>'
        )
    if not dots:
        return ""
    return (
        f'<figure class="of-pitch" role="img" aria-label="{esc(label)} {name}">'
        '<svg viewBox="0 0 100 64" preserveAspectRatio="none" aria-hidden="true">'
        '<rect x="1" y="1" width="98" height="62" rx="2" class="of-pitch__line"/>'
        '<line x1="50" y1="1" x2="50" y2="63" class="of-pitch__line"/>'
        '<circle cx="50" cy="32" r="8" class="of-pitch__line"/>'
        '<rect x="1" y="18" width="14" height="28" class="of-pitch__line"/>'
        '<rect x="85" y="18" width="14" height="28" class="of-pitch__line"/>'
        f'<g class="of-pitch__dot">{"".join(dots)}</g>'
        "</svg>"
        f'<figcaption>{name}</figcaption></figure>'
    )


def chips(items: Iterable[tuple[str, str]], *, muted: Iterable[str] = ()) -> str:
    """Link chips: ``(label, href)`` pairs. A muted set is rendered last."""
    def _chip(label: str, href: str, extra: str = "") -> str:
        return f'<a class="of-chip{extra}" href="{esc(href)}">{esc(label)}</a>'

    parts = [_chip(label, href) for label, href in items]
    parts.extend(_chip(label, href, " of-chip--muted") for label, href in muted)
    return f'<div class="of-chips">{"".join(parts)}</div>' if parts else ""
