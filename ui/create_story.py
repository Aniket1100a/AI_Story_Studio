from __future__ import annotations

import streamlit as st
from pydantic import ValidationError

from automation.pipeline import run_story_generation
from database.models import (
    CATEGORIES, DURATION_PRESETS, LANGUAGES, PLATFORMS, VISUAL_STYLES, StoryRequest,
)
from ui.common import get_db, require_gemini
from ui.story_view import _handle_error, render_story


def render() -> None:
    db = get_db()
    st.header("Create Story")
    st.caption("Describe an idea; Gemini writes the story, scene plan and image prompts.")

    prompt = st.text_area("Story idea / description", height=130,
                          placeholder="A lighthouse keeper hears knocking from beneath the sea…")
    c1, c2, c3 = st.columns(3)
    title = c1.text_input("Title (optional)")
    category = c2.selectbox("Category", CATEGORIES)
    lang_choice = c3.selectbox("Language", LANGUAGES + ["Other…"])
    language = lang_choice
    if lang_choice == "Other…":
        language = st.text_input("Other language (must be supported by Gemini and the voice service)")

    c4, c5, c6 = st.columns(3)
    preset = c4.selectbox("Duration", list(DURATION_PRESETS) + ["Custom duration"], index=2)
    if preset == "Custom duration":
        duration = c4.number_input("Seconds", min_value=10, max_value=600, value=75, step=5)
    else:
        duration = DURATION_PRESETS[preset]
    audience = c5.text_input("Target audience", value="General audience")

    default_visual_style = db.get_setting("default_visual_style", VISUAL_STYLES[0])
    if default_visual_style not in VISUAL_STYLES:
        default_visual_style = VISUAL_STYLES[0]
    visual_style = c6.selectbox(
        "Visual style", VISUAL_STYLES,
        index=VISUAL_STYLES.index(default_visual_style),
    )

    c7, c8 = st.columns(2)
    story_style = c7.text_input("Story style (optional)", placeholder="e.g. slow-burn, twist ending")
    narration_style = c8.text_input("Narration style (optional)", placeholder="e.g. whispering, dramatic")
    platforms = st.multiselect("Publishing platforms (used in Phase 4)", PLATFORMS)

    force = st.checkbox("Generate even if a very similar story already exists", value=False)

    if st.button("Generate Story", type="primary"):
        try:
            req = StoryRequest(prompt=prompt, title=title, category=category,
                               language=language.strip() or "Hindi", audience=audience,
                               duration_seconds=int(duration), story_style=story_style,
                               narration_style=narration_style, visual_style=visual_style,
                               platforms=platforms)
        except ValidationError:
            st.error("Please enter a story idea (at least 5 characters).")
            return
        dup = db.find_duplicate(req)
        if dup and not force:
            st.warning(f"A similar story already exists (#{dup['id']} “{dup['title']}”). "
                       "Open it in Story Library, or tick the box above to generate anyway.")
            return
        gem = require_gemini(db)
        if gem is None:
            return
        story_id = db.create_story(req)
        with st.spinner("Writing your story… this can take up to a minute."):
            try:
                run_story_generation(db, gem, story_id)
            except Exception as exc:  # noqa: BLE001
                st.error(_handle_error(exc))
                st.caption("The attempt was saved as a failed story; you can retry it from Story Library.")
                return
        st.session_state["last_story_id"] = story_id
        st.success("Story generated and saved to your library.")

    last = st.session_state.get("last_story_id")
    if last and db.get_story(last):
        st.divider()
        render_story(db, last, key_prefix="create")
