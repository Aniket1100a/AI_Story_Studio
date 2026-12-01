"""Shared UI helpers: cached DB, Gemini factory, theme CSS, badges."""
from __future__ import annotations

import html

import streamlit as st

from config.settings import load_settings, settings
from database.database import Database
from services.gemini_service import GeminiNotConfigured, GeminiService

CSS = """
<style>
.block-container {padding-top: 2rem; max-width: 1200px;}
h1, h2, h3 {letter-spacing: -0.01em;}
.card {background:#141821; border:1px solid #232938; border-radius:14px; padding:16px 18px;}
.badge {display:inline-block; padding:2px 10px; border-radius:999px; font-size:12px;
        font-weight:600; border:1px solid transparent;}
.badge.ok {background:#10301f; color:#5be39a; border-color:#1d5a3a;}
.badge.warn {background:#33290f; color:#f2c14e; border-color:#5a4a1d;}
.badge.err {background:#3a1518; color:#ff7b86; border-color:#6a232a;}
.badge.info {background:#1b2240; color:#8fa5ff; border-color:#2c3a70;}
.muted {color:#8b93a7; font-size:13px;}
</style>
"""

_STATUS_CLASS = {
    "SCRIPT_READY": "ok", "PUBLISHED": "ok", "COMPLETED": "ok", "READY_TO_PUBLISH": "ok",
    "FAILED": "err", "PENDING": "info", "WAITING_FOR_APPROVAL": "warn",
}


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def badge(text: str, kind: str | None = None) -> str:
    kind = kind or _STATUS_CLASS.get(text, "info")
    return f'<span class="badge {kind}">{html.escape(text.replace("_", " "))}</span>'


@st.cache_resource
def get_db() -> Database:
    return Database()


def active_model(db: Database) -> str:
    return db.get_setting("gemini_model") or load_settings().gemini_model


def get_gemini(db: Database) -> GeminiService:
    """Build a Gemini client; every API request is counted locally for the dashboard."""
    cfg = load_settings()
    return GeminiService(
        cfg.gemini_api_key, active_model(db),
        on_request=lambda _model: db.increment_usage("gemini"))


def gemini_ready() -> bool:
    return load_settings().has_gemini_key


def require_gemini(db: Database) -> GeminiService | None:
    try:
        return get_gemini(db)
    except GeminiNotConfigured as exc:
        st.error(str(exc))
        return None


def coming_soon(title: str, phase: int, bullets: list[str]) -> None:
    st.header(title)
    st.info(f"Not built yet — planned for Phase {phase}. Nothing on this page is simulated.")
    st.markdown("\n".join(f"- {b}" for b in bullets))
