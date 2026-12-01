from __future__ import annotations

import os
from pathlib import Path

import streamlit as st

from config.settings import settings
from database.database import Database
from services.media_generation import (
    generate_scene_audio,
    generate_scene_image_from_prompt,
    generate_scene_subtitles,
    list_available_voices,
    save_uploaded_image,
)
from services.video_renderer import VideoRenderError, render_story_video
from ui.common import badge, get_db, gemini_ready, require_gemini


def _asset_exists(path_value: str | None) -> bool:
    return bool(path_value) and Path(path_value).exists()


def _clear_missing_scene_asset(db: Database, story_id: int, scene_no: int) -> None:
    db.set_scene_asset(story_id, scene_no, "image", None, status="PENDING")


def render() -> None:
    db = get_db()
    st.header("Video Studio")
    st.caption("Phase 2 media generation: scenes, references, image fallback, narration and subtitles")

    stories = db.list_stories(limit=100)
    if not stories:
        st.info("Generate or open a story from the Story Library to continue with scene media generation.")
        return

    story_id = st.selectbox(
        "Story",
        [s["id"] for s in stories],
        format_func=lambda sid: f"#{sid} · {db.get_story(sid)['title'] or 'Untitled'}",
    )
    story = db.get_story(story_id)
    if not story:
        return

    language = story.get("language", "Hindi")
    voice_options = list_available_voices(language) or list_available_voices("English")
    selected_voice = st.selectbox("Narration voice", voice_options or ["default"], index=0)

    st.subheader("Generate full video")
    render_mode = st.selectbox("Render mode", ["single", "split"], index=0, key=f"render_mode_{story_id}")
    chunk_size = st.slider("Scenes per short video", min_value=1, max_value=10, value=3, key=f"chunk_size_{story_id}")
    ratio = st.selectbox("Output ratio", ["9:16", "1:1", "16:9"], index=0, key=f"ratio_{story_id}")
    if st.button("Generate full video for selected story", key=f"full_render_{story_id}"):
        with st.spinner("Rendering the selected story..."):
            try:
                for scene in db.get_scenes(story_id):
                    scene_no = scene["scene_number"]
                    if not scene.get("asset_path") or not Path(scene["asset_path"]).exists():
                        generated = generate_scene_image_from_prompt(
                            story_id,
                            scene_no,
                            scene["visual_prompt"],
                            fallback_to_upload=False,
                        )
                        if generated:
                            db.set_scene_asset(story_id, scene_no, "image", generated, status="READY")
                result = render_story_video(story_id, chunk_mode=render_mode, chunk_size=chunk_size, aspect_ratio=ratio)
                if isinstance(result, list):
                    st.success(f"Rendered {len(result)} short videos for this story.")
                    for item in result:
                        st.write(item)
                else:
                    st.success(f"Full video created: {result}")
                    st.video(result)
            except Exception as exc:  # pragma: no cover - UI path only
                st.error(f"Full video render failed: {exc}")

    auto_key = f"auto_media_{story_id}"
    if not st.session_state.get(auto_key, False):
        with st.spinner("Auto-generating missing scene media for this story..."):
            try:
                _auto_generate_missing_scene_media(db, story_id, db.get_scenes(story_id), language, selected_voice)
                st.session_state[auto_key] = True
            except Exception as exc:  # pragma: no cover - UI path only
                st.warning(f"Automatic media generation was skipped: {exc}")
                st.session_state[auto_key] = True

    scenes = db.get_scenes(story_id)
    if not scenes:
        st.info("This story has no generated scenes yet.")
        return

    if not voice_options:
        st.warning("The selected language has no supported Edge TTS voice. The UI will still allow subtitles and local assets, but narration generation may fail gracefully.")

    if not gemini_ready():
        st.warning("Gemini is not configured, so the app will only use local image uploads and saved prompts.")
    else:
        st.caption(f"Image generation model: {settings.image_model or 'cloudflare/@cf/black-forest-labs/flux-1-schnell'}")

    st.subheader("Scene assets")
    for scene in scenes:
        scene_no = scene["scene_number"]
        if scene.get("asset_path") and not Path(scene["asset_path"]).exists():
            _clear_missing_scene_asset(db, story_id, scene_no)
            scene["asset_path"] = None
        left, right = st.columns([2, 1])
        with left:
            st.markdown(f"### Scene {scene_no}")
            st.write(scene["narration"])
            st.code(scene["visual_prompt"], language=None)
            if scene.get("asset_path"):
                st.image(scene["asset_path"], caption="Stored scene image")
            else:
                st.caption("No stored image for this scene.")
            uploaded = st.file_uploader(
                f"Upload image for scene {scene_no}",
                type=["png", "jpg", "jpeg", "webp"],
                key=f"img_{story_id}_{scene_no}",
                label_visibility="collapsed",
            )
            if uploaded is not None:
                temp_path = f"scene_{scene_no}_{uploaded.name}"
                with open(temp_path, "wb") as f:
                    f.write(uploaded.getvalue())
                try:
                    saved = save_uploaded_image(story_id, temp_path, scene_number=scene_no)
                    st.success(f"Saved uploaded image: {saved}")
                    os.remove(temp_path)
                    db.set_scene_asset(story_id, scene_no, "image", saved, status="READY")
                except Exception as exc:  # pragma: no cover - UI surfacing only
                    st.error(f"Upload failed: {exc}")
        with right:
            if st.button(f"Generate image {scene_no}", key=f"gen_img_{story_id}_{scene_no}"):
                try:
                    generated = generate_scene_image_from_prompt(
                        story_id,
                        scene_no,
                        scene["visual_prompt"],
                        fallback_to_upload=False,
                    )
                    if generated:
                        db.set_scene_asset(story_id, scene_no, "image", generated, status="READY")
                        st.success(f"Image ready: {generated}")
                    else:
                        st.warning("Image generation returned no file. Upload a local image instead.")
                except Exception as exc:  # pragma: no cover - UI surfacing only
                    st.warning(f"Image generation unavailable: {exc} Upload a local image instead.")
            if st.button(f"Generate audio {scene_no}", key=f"gen_audio_{story_id}_{scene_no}"):
                try:
                    path = generate_scene_audio(story_id, scene_no, scene["narration"], language, selected_voice)
                    st.success(f"Audio saved: {path}")
                    st.audio(path)
                except Exception as exc:  # pragma: no cover - UI surfacing only
                    st.error(f"Audio failed: {exc}")
            if st.button(f"Generate subtitles {scene_no}", key=f"gen_sub_{story_id}_{scene_no}"):
                try:
                    path = generate_scene_subtitles(story_id, scene_no, scene["narration"], language)
                    st.success(f"Subtitles saved: {path}")
                    st.code(open(path, "r", encoding="utf-8").read()[:800], language=None)
                except Exception as exc:  # pragma: no cover - UI surfacing only
                    st.error(f"Subtitle generation failed: {exc}")

        st.divider()

    st.subheader("Render video")
    with st.form("render_form"):
        video_title = st.text_input("Video title", value=story.get("title", ""))
        video_description = st.text_area("Video description", value=story.get("description", ""))
        video_language = st.selectbox("Video language", ["English", "Hindi"], index=0)
        video_voice = st.selectbox("Voice for narration", voice_options, index=0)
        video_quality = st.selectbox("Video quality", ["480p", "720p", "1080p"], index=1)
        video_chunks = st.slider("Chunks for short video", 1, 10, 3)
        aspect_ratio = st.selectbox("Aspect ratio", ["9:16", "1:1", "16:9"], index=0)
        st.caption("Rendering options are experimental and may fail.")
        submitted = st.form_submit_button("Render video")
        if submitted:
            with st.spinner("Rendering video..."):
                try:
                    video_path = render_story_video(
                        story_id,
                        title=video_title,
                        description=video_description,
                        language=video_language,
                        voice=video_voice,
                        quality=video_quality,
                        chunks=video_chunks,
                        aspect_ratio=aspect_ratio,
                    )
                    st.success(f"Video rendered: {video_path}")
                    st.video(video_path)
                except VideoRenderError as exc:
                    st.error(f"Video rendering failed: {exc}")
                except Exception as exc:  # pragma: no cover - UI surfacing only
                    st.error(f"Unexpected error: {exc}")

    st.subheader("Story video automation")
    render_mode = st.selectbox("Render mode", ["single", "split"], index=0)
    chunk_size = st.slider("Scenes per short video", min_value=1, max_value=10, value=3)
    ratio = st.selectbox("Output ratio", ["9:16", "1:1", "16:9"], index=0)

    col_a, col_b = st.columns(2)
    with col_a:
        if st.button("Generate all missing scene media", key=f"gen_all_{story_id}"):
            try:
                for scene in scenes:
                    scene_no = scene["scene_number"]
                    current = db.get_scenes(story_id)
                    current_scene = next((s for s in current if s["scene_number"] == scene_no), None)
                    if not current_scene or not current_scene.get("asset_path"):
                        generated = generate_scene_image_from_prompt(story_id, scene_no, scene["visual_prompt"], fallback_to_upload=False)
                        if generated:
                            db.set_scene_asset(story_id, scene_no, "image", generated, status="READY")
                    audio = db.get_scene_media(story_id, scene_no, "audio")
                    if not audio:
                        path = generate_scene_audio(story_id, scene_no, scene["narration"], language, selected_voice)
                        st.write(f"Audio created: {path}")
                    subtitle = db.get_scene_media(story_id, scene_no, "subtitle")
                    if not subtitle:
                        path = generate_scene_subtitles(story_id, scene_no, scene["narration"], language)
                        st.write(f"Subtitles created: {path}")
                st.success("All missing media assets were generated for this story.")
                st.rerun()
            except Exception as exc:  # pragma: no cover - UI path only
                st.error(f"Automation failed: {exc}")
    with col_b:
        if st.button("Render final video", key=f"render_final_{story_id}"):
            try:
                result = render_story_video(story_id, chunk_mode=render_mode, chunk_size=chunk_size, aspect_ratio=ratio)
                if isinstance(result, list):
                    st.success(f"Rendered {len(result)} chunked videos.")
                    for item in result:
                        st.write(item)
                else:
                    st.success(f"Final video created: {result}")
                    st.video(result)
            except Exception as exc:  # pragma: no cover - UI path only
                st.error(f"Video render failed: {exc}")

    st.caption("Full automation: generate story scenes -> produce missing audio/subtitles -> render final MP4 or short-video chunks.")

    # Auto-generate missing scene media on story selection
    if st.button("Auto-generate missing media for this story"):
        _auto_generate_missing_scene_media(db, story_id, scenes, language, selected_voice)


def _auto_generate_missing_scene_media(db: Database, story_id: int, scenes: list[dict], language: str, selected_voice: str) -> None:
    for scene in scenes:
        scene_no = scene["scene_number"]
        if not scene.get("asset_path"):
            generated = generate_scene_image_from_prompt(
                story_id,
                scene_no,
                scene["visual_prompt"],
                fallback_to_upload=False,
            )
            if generated:
                db.set_scene_asset(story_id, scene_no, "image", generated, status="READY")

        audio = db.get_scene_media(story_id, scene_no, "audio")
        if not audio:
            generate_scene_audio(story_id, scene_no, scene["narration"], language, selected_voice)

        subtitle = db.get_scene_media(story_id, scene_no, "subtitle")
        if not subtitle:
            generate_scene_subtitles(story_id, scene_no, scene["narration"], language)
