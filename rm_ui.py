"""Q Agency look and feel, plus small display helpers."""

from __future__ import annotations

import html
import re
from datetime import date

import pandas as pd
import streamlit as st

# Q Agency palette, taken from qagency.com.au
INDIGO = "#5256ff"
INDIGO_PALE = "#e8e9ff"
INDIGO_TINT = "#dde0ff"
NAVY = "#001437"
MUTED = "#5b6478"

FONT_URL = "https://fonts.googleapis.com/css2?family=Google+Sans:wght@400;500;600;700&display=swap"

CSS = f"""
<style>
  @import url('{FONT_URL}');
  .block-container {{ padding-top: 4.2rem; padding-bottom: 4rem; max-width: 1380px; }}
  .qa, .qa * {{ font-family: 'Google Sans', system-ui, sans-serif; box-sizing: border-box; }}

  .qa-header {{
    display: flex; align-items: center; gap: 1.1rem;
    background: {INDIGO}; color: #fff; border-radius: 18px;
    padding: 1.4rem 1.6rem; margin-bottom: 1.2rem;
  }}
  .qa-mark {{
    flex: none; width: 3rem; height: 3rem; border-radius: 50%;
    background: #fff; color: {INDIGO}; display: grid; place-items: center;
    font-weight: 700; font-size: 1.5rem; line-height: 1;
  }}
  .qa-title {{ font-size: 1.55rem; font-weight: 600; line-height: 1.2; letter-spacing: -0.01em; }}
  .qa-sub {{ font-size: 0.98rem; opacity: 0.88; margin-top: 0.2rem; }}
  .qa-tag {{
    margin-left: auto; flex: none; font-size: 0.8rem; font-weight: 500;
    border: 1px solid rgba(255,255,255,0.45); border-radius: 999px; padding: 0.3rem 0.8rem;
  }}

  .qa-cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 0.8rem; margin: 0.4rem 0 1.1rem; }}
  .qa-card {{
    background: #fff; border: 1px solid {INDIGO_TINT}; border-radius: 14px;
    padding: 0.95rem 1.05rem; border-top: 4px solid {INDIGO};
  }}
  .qa-card.is-quiet {{ border-top-color: {INDIGO_TINT}; }}
  .qa-card-value {{ font-size: 1.75rem; font-weight: 600; color: {NAVY}; line-height: 1.15; }}
  .qa-card-label {{ font-size: 0.86rem; font-weight: 500; color: {NAVY}; margin-top: 0.15rem; }}
  .qa-card-hint {{ font-size: 0.78rem; color: {MUTED}; margin-top: 0.15rem; }}

  .qa-note {{
    background: {INDIGO_PALE}; color: {NAVY}; border-radius: 12px;
    padding: 0.85rem 1.05rem; font-size: 0.93rem; margin: 0.3rem 0 0.9rem;
  }}
  .qa-note b {{ font-weight: 600; }}
  .qa-pill {{
    display: inline-block; background: {INDIGO_PALE}; color: {INDIGO};
    border-radius: 999px; padding: 0.18rem 0.7rem; font-size: 0.82rem; font-weight: 600;
  }}
  .qa-pill.is-empty {{ background: #f1f2f6; color: {MUTED}; }}
  .qa-h {{ font-size: 1.08rem; font-weight: 600; color: {NAVY}; margin: 0.2rem 0 0.1rem; }}
  .qa-p {{ font-size: 0.9rem; color: {MUTED}; margin-bottom: 0.5rem; }}

  .stTabs [data-baseweb="tab-list"] {{ gap: 0.35rem; }}
  .stTabs [data-baseweb="tab"] {{ font-weight: 500; padding: 0.55rem 0.95rem; }}
  .stTabs [aria-selected="true"] {{ font-weight: 600; }}
  [data-testid="stSidebar"] .qa-h {{ margin-top: 0.8rem; }}
</style>
"""


THEME = {
    "theme.base": "light",
    "theme.primaryColor": INDIGO,
    "theme.backgroundColor": "#ffffff",
    "theme.secondaryBackgroundColor": "#f3f3ff",
    "theme.textColor": NAVY,
    "theme.linkColor": INDIGO,
    "theme.borderColor": INDIGO_TINT,
    "theme.baseRadius": "0.6rem",
    "theme.font": f"Google Sans:{FONT_URL}, sans-serif",
    "theme.headingFont": f"Google Sans:{FONT_URL}, sans-serif",
}


def apply_theme() -> None:
    """Set the Q Agency theme from code.

    The theme normally comes from .streamlit/config.toml, but that hidden folder
    is easy to lose when uploading to GitHub. If the purple is not already
    active, set every theme option here and rerun once so it takes effect.
    """
    if str(st.get_option("theme.primaryColor") or "").lower() == INDIGO:
        return
    try:
        for option, value in THEME.items():
            st._config.set_option(option, value)
    except Exception:
        return  # an older or newer Streamlit that refuses; the app still works unthemed
    if not st.session_state.get("_qa_theme_applied"):
        st.session_state["_qa_theme_applied"] = True
        st.rerun()


def inject_style() -> None:
    st.html(CSS)


def header(title: str, subtitle: str) -> None:
    st.html(
        f"""
        <div class="qa qa-header">
          <div class="qa-mark" aria-hidden="true">Q</div>
          <div>
            <div class="qa-title">{html.escape(title)}</div>
            <div class="qa-sub">{html.escape(subtitle)}</div>
          </div>
          <div class="qa-tag">Q Agency</div>
        </div>
        """
    )


def cards(items: list[tuple]) -> None:
    """items: (label, value, hint, quiet?)"""
    parts = []
    for item in items:
        label, value, hint = item[0], item[1], item[2] if len(item) > 2 else ""
        quiet = " is-quiet" if len(item) > 3 and item[3] else ""
        shown = f"{value:,}" if isinstance(value, int) else html.escape(str(value))
        parts.append(
            f'<div class="qa-card{quiet}"><div class="qa-card-value">{shown}</div>'
            f'<div class="qa-card-label">{html.escape(label)}</div>'
            f'<div class="qa-card-hint">{html.escape(hint)}</div></div>'
        )
    st.html(f'<div class="qa qa-cards">{"".join(parts)}</div>')


def note(text_html: str) -> None:
    """A purple callout. Pass trusted HTML only (no user input)."""
    st.html(f'<div class="qa qa-note">{text_html}</div>')


def heading(title: str, text: str = "") -> None:
    extra = f'<div class="qa-p">{html.escape(text)}</div>' if text else ""
    st.html(f'<div class="qa"><div class="qa-h">{html.escape(title)}</div>{extra}</div>')


def pill(count: int, noun: str) -> None:
    empty = " is-empty" if not count else ""
    st.html(f'<div class="qa"><span class="qa-pill{empty}">{count:,} {html.escape(noun)}</span></div>')


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def filename(project: str, name: str) -> str:
    prefix = slugify(project) or "redirects"
    return f"{prefix}-{name}-{date.today().isoformat()}.csv"


def download(frame: pd.DataFrame, label: str, file_name: str, key: str, primary: bool = False) -> None:
    """A CSV download button. Plain UTF-8 with no BOM, which Shopify's importer expects."""
    st.download_button(
        label,
        data=frame.to_csv(index=False).encode("utf-8"),
        file_name=file_name,
        mime="text/csv",
        key=key,
        type="primary" if primary else "secondary",
        disabled=frame.empty,
        icon=":material/download:",
    )


def table(frame: pd.DataFrame, key: str, height: int = 420) -> None:
    st.dataframe(frame, width="stretch", hide_index=True, height=min(height, 38 * (len(frame) + 1) + 6) if len(frame) else 110, key=key)
