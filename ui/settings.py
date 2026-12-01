from __future__ import annotations

import streamlit as st

from config.settings import settings
from database.models import DURATION_PRESETS, LANGUAGES, VISUAL_STYLES
from services.gemini_service import GeminiError
from ui.common import active_model, badge, get_db, gemini_ready, require_gemini


def render_connections() -> None:
    db = get_db()
    st.header("API Connections")
    st.subheader("Google Gemini")
    if gemini_ready():
        key = settings.gemini_api_key
        st.markdown(f"{badge('API key found', 'ok')} ending in `…{key[-4:]}` · "
                    f"model `{active_model(db)}`", unsafe_allow_html=True)
    else:
        st.markdown(badge("No API key", "err"), unsafe_allow_html=True)
        st.write("Add `GEMINI_API_KEY` to the `.env` file next to `app.py` and restart the app. "
                 "A Google AI Pro subscription does not by itself provide API quota; use a "
                 "key from Google AI Studio and check its limits there.")
    if st.button("Test connection (uses 1 API request)", disabled=not gemini_ready()):
        gem = require_gemini(db)
        if gem:
            try:
                st.success(f"Gemini replied: {gem.ping()}")
            except GeminiError as exc:
                st.error(str(exc))

    st.subheader("Social platforms")
    for name in ("YouTube", "Facebook Page", "Instagram (professional account)"):
        st.markdown(f"**{name}** {badge('Not connected — Phase 4', 'warn')}", unsafe_allow_html=True)
    st.subheader("Visual generation")
    st.markdown(badge("Phase 2", "info") + " Image/video providers will be added after checking "
                "which official APIs and free quotas exist. Local images will be the fallback.",
                unsafe_allow_html=True)


def render_settings() -> None:
    db = get_db()
    st.header("Settings")
    st.caption(f"Timezone: {settings.timezone} (set APP_TIMEZONE in .env to change)")
    model = st.text_input("Gemini model", value=active_model(db),
                          help="Any model name your API key can access. Saved locally; not a secret.")
    c1, c2, c3 = st.columns(3)
    lang = c1.selectbox("Default language", LANGUAGES,
                        index=LANGUAGES.index(db.get_setting("default_language", "Hindi")))
    styles = VISUAL_STYLES
    style = c2.selectbox("Default visual style", styles,
                         index=styles.index(db.get_setting("default_visual_style", styles[0])))
    dur_keys = list(DURATION_PRESETS)
    dur = c3.selectbox("Default duration", dur_keys,
                       index=dur_keys.index(db.get_setting("default_duration", "60 seconds")))
    if st.button("Save settings", type="primary"):
        if not model.strip():
            st.error("Model name cannot be empty.")
            return
        db.set_setting("gemini_model", model.strip())
        db.set_setting("default_language", lang)
        db.set_setting("default_visual_style", style)
        db.set_setting("default_duration", dur)
        st.success("Saved.")
    st.info("API keys are read from `.env` and are never stored in the database.")
