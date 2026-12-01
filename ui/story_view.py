"""Rendering of one saved story (shared by Create Story and Story Library)."""
from __future__ import annotations

import streamlit as st

from automation.pipeline import run_story_generation
from database.database import DuplicateJobError
from modules.story_generator import regenerate_scene
from services import storage_service
from services.gemini_service import GeminiError, GeminiQuotaExceeded
from ui.common import badge, require_gemini


def _flash(key: str) -> None:
    msg = st.session_state.pop(key, None)
    if msg:
        kind, text = msg
        getattr(st, kind)(text)


def render_story(db, story_id: int, key_prefix: str = "view") -> None:
    story = db.get_story(story_id)
    if not story:
        st.warning("Story not found.")
        return
    _flash(f"{key_prefix}_flash")

    st.markdown(f"### {story['title'] or '(untitled)'}  {badge(story['status'])}",
                unsafe_allow_html=True)
    st.caption(f"#{story['id']} · {story['category']} · {story['language']} · "
               f"{story['duration']}s · {story['visual_style']} · created {story['created_at']}"
               + (f" · model {story['model']}" if story["model"] else ""))

    if story["status"] == "FAILED":
        st.error(story["error_message"] or "Generation failed.")
        if st.button("Retry generation", key=f"{key_prefix}_retry_{story_id}"):
            _regenerate_full(db, story_id, key_prefix)
        return
    scenes = db.get_scenes(story_id)
    if not scenes:
        st.info("No generated content yet.")
        return

    result = db.load_result(story_id)
    warn = result.duration_warning(story["duration"])
    if warn:
        st.warning(warn)
    missing = result.unknown_character_refs()
    if missing:
        st.warning("Scenes mention characters without a definition: " + ", ".join(missing))

    tabs = st.tabs(["Overview", "Script", "Scenes", "Characters", "Export"])
    meta = story["meta"]
    with tabs[0]:
        st.markdown(f"**Hook:** {meta.get('hook', '')}")
        st.markdown(f"**Ending / twist:** {meta.get('ending_twist', '')}")
        st.markdown("**Video description**")
        st.write(meta.get("video_description", ""))
        st.markdown("**Hashtags:** " + " ".join(meta.get("hashtags", [])))
        st.markdown("**Thumbnail prompt**")
        st.code(meta.get("thumbnail_prompt", ""), language=None)
        st.caption(f"Original idea: {story['prompt']}")
    with tabs[1]:
        st.text_area("Full narration script", story["script"], height=300,
                     key=f"{key_prefix}_script_{story_id}", disabled=True)
    with tabs[2]:
        for s in scenes:
            n = s["scene_number"]
            with st.expander(f"Scene {n} · {s['duration']:.0f}s · {s['narration'][:60]}…"):
                st.markdown(f"**Narration:** {s['narration']}")
                if s["dialogue"]:
                    st.markdown(f"**Dialogue:** {s['dialogue']}")
                st.markdown(f"**Characters:** {', '.join(s['characters']) or '—'}")
                st.markdown(f"**Environment:** {s['environment']}  \n"
                            f"**Camera:** {s['camera_angle']}  \n**Lighting:** {s['lighting']}")
                st.markdown(f"**Sound effects:** {', '.join(s['sound_effects']) or '—'} · "
                            f"**Transition:** {s['transition']}")
                st.markdown("**Visual prompt**")
                st.code(s["visual_prompt"], language=None)
                instr = st.text_input("Optional instruction for the new version",
                                      key=f"{key_prefix}_instr_{story_id}_{n}")
                if st.button(f"Regenerate scene {n}", key=f"{key_prefix}_rs_{story_id}_{n}"):
                    _regenerate_scene(db, story_id, n, instr, key_prefix)
    with tabs[3]:
        for c in db.get_characters(story_id):
            st.markdown(f"**{c['character_name']}** — {c['role']}")
            st.write(c["character_description"])
        st.caption("Gemini text prompts keep descriptions consistent, but image models "
                   "cannot guarantee identical faces across scenes.")
    with tabs[4]:
        st.download_button("Download story JSON", storage_service.export_story_json(result),
                           file_name=f"story_{story_id}.json", mime="application/json",
                           key=f"{key_prefix}_dl_{story_id}")
        st.divider()
        if st.button("Regenerate whole story", key=f"{key_prefix}_regen_{story_id}"):
            _regenerate_full(db, story_id, key_prefix)


def _handle_error(exc: Exception) -> str:
    if isinstance(exc, GeminiQuotaExceeded):
        return f"{exc}"
    if isinstance(exc, (GeminiError, DuplicateJobError)):
        return str(exc)
    return f"Unexpected error: {exc}"


def _regenerate_full(db, story_id: int, key_prefix: str) -> None:
    gem = require_gemini(db)
    if gem is None:
        return
    with st.spinner("Regenerating story…"):
        try:
            run_story_generation(db, gem, story_id)
            st.session_state[f"{key_prefix}_flash"] = ("success", "Story regenerated.")
        except Exception as exc:  # noqa: BLE001 - surfaced to the user
            st.session_state[f"{key_prefix}_flash"] = ("error", _handle_error(exc))
    st.rerun()


def _regenerate_scene(db, story_id: int, n: int, instruction: str, key_prefix: str) -> None:
    gem = require_gemini(db)
    if gem is None:
        return
    with st.spinner(f"Regenerating scene {n}…"):
        try:
            scene = regenerate_scene(db.story_request(story_id), db.load_result(story_id),
                                     n, gem, instruction)
            db.update_scene(story_id, scene)
            st.session_state[f"{key_prefix}_flash"] = ("success", f"Scene {n} regenerated.")
        except Exception as exc:  # noqa: BLE001
            st.session_state[f"{key_prefix}_flash"] = ("error", _handle_error(exc))
    st.rerun()
