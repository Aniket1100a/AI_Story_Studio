"""Local file storage helpers. Per-story assets live in storage/<kind>/story_<id>/."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from config.settings import settings
from database.models import StoryResult

KINDS = ("scripts", "images", "audio", "videos", "thumbnails")


def story_dir(kind: str, story_id: int, create: bool = True) -> Path:
    if kind not in KINDS:
        raise ValueError(f"unknown storage kind: {kind}")
    p = settings.storage_dir / kind / f"story_{story_id}"
    if create:
        p.mkdir(parents=True, exist_ok=True)
    return p


def save_script_json(story_id: int, result: StoryResult) -> Path:
    """Write a JSON backup of the generated story next to the database record."""
    path = story_dir("scripts", story_id) / "story.json"
    path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    return path


def delete_story_files(story_id: int) -> None:
    for kind in KINDS:
        p = story_dir(kind, story_id, create=False)
        if p.exists():
            shutil.rmtree(p, ignore_errors=True)


def export_story_json(result: StoryResult) -> str:
    data = result.model_dump()
    data["script"] = result.script
    return json.dumps(data, ensure_ascii=False, indent=2)
