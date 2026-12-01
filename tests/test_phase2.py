from __future__ import annotations

import os
from pathlib import Path

import pytest

from database.database import Database
from database.models import StoryRequest, StoryScene, StoryResult, StoryCharacter
from services.media_generation import (
    calculate_subtitle_timing,
    generate_scene_audio,
    generate_scene_subtitles,
    list_available_voices,
    save_uploaded_image,
)


@pytest.fixture
def db(tmp_path):
    return Database(tmp_path / "phase2.db")


def test_character_reference_and_asset_tracking(db):
    sid = db.create_story(StoryRequest(prompt="A boy in a rainstorm", language="Hindi", duration_seconds=30))
    db.save_generated(sid, StoryResult(
        title="Rain",
        hook="Start",
        characters=[StoryCharacter(name="Aarav", role="lead", description="young boy, dark hair, blue raincoat")],
        scenes=[StoryScene(scene_number=1, narration="Aarav runs home.", duration_seconds=7.0, visual_prompt="Aarav in rain")],
    ), "fake")
    db.save_character_reference(sid, "Aarav", "young boy, dark hair, blue raincoat", "lead", "ref.png")
    assert db.get_characters(sid)[0]["reference_asset"] == "ref.png"
    db.set_scene_asset(sid, 1, "image", "/tmp/scene1.png", status="READY")
    assert db.get_scene_media(sid, 1, "image")["status"] == "READY"


def test_subtitle_timing_is_reasonable():
    cues = calculate_subtitle_timing("This is a short narration for a scene.")
    assert cues and cues[0][0] == 0.0
    assert all(end > start for start, end, _ in cues)


def test_save_uploaded_image_copies_file(tmp_path):
    source = tmp_path / "source.png"
    source.write_bytes(b"fake")
    story_dir = tmp_path / "storage"
    # not used; just proves the helper accepts a file path
    saved = save_uploaded_image(7, source, scene_number=2)
    assert Path(saved).exists()


def test_language_voice_lookup_has_expected_support():
    assert "hi-IN-NehaNeural" in list_available_voices("Hindi")
    assert "mr-IN-AarohiNeural" in list_available_voices("Marathi")
    assert "en-US-AriaNeural" in list_available_voices("English")
