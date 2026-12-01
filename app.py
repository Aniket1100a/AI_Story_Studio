"""AI Story Studio — Streamlit entry point.  Run:  streamlit run app.py"""
import streamlit as st

from config.logging_config import setup_logging

setup_logging()

from ui import analytics, create_story, dashboard, publishing, settings, story_library, video_studio  # noqa: E402
from ui.common import inject_css  # noqa: E402

st.set_page_config(page_title="AI Story Studio", page_icon="🎬", layout="wide")
inject_css()

PAGES = {
    "Dashboard": dashboard.render,
    "Create Story": create_story.render,
    "Story Library": story_library.render,
    "Video Studio": video_studio.render,
    "Publishing Manager": publishing.render_manager,
    "Scheduled Posts": publishing.render_scheduled,
    "Analytics": analytics.render,
    "API Connections": settings.render_connections,
    "Settings": settings.render_settings,
}

with st.sidebar:
    st.markdown("## 🎬 AI Story Studio")
    page = st.radio("Navigation", list(PAGES), label_visibility="collapsed")
    st.caption("Phase 1: story generation & library")

PAGES[page]()
