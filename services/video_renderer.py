"""Render scene assets into final video outputs using FFmpeg."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from database.database import Database
from services.storage_service import story_dir


class VideoRenderError(RuntimeError):
    """Raised when a video render or concatenation fails."""


def _ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def ensure_story_scene_assets(db: Database, story_id: int) -> list[dict[str, Any]]:
    """Return scene metadata with asset paths filled in for image/audio/subtitles."""
    scenes = db.get_scenes(story_id)
    ready: list[dict[str, Any]] = []
    for scene in scenes:
        scene_no = int(scene["scene_number"])
        image = scene.get("asset_path")
        audio = db.get_scene_media(story_id, scene_no, "audio")
        subtitle = db.get_scene_media(story_id, scene_no, "subtitle")
        ready.append({
            "scene_number": scene_no,
            "narration": scene.get("narration", ""),
            "duration": float(scene.get("duration") or 0.0),
            "image_path": image,
            "audio_path": audio["asset_path"] if audio else None,
            "subtitle_path": subtitle["asset_path"] if subtitle else None,
        })
    return ready


def _aspect_dimensions(aspect_ratio: str = "9:16") -> tuple[int, int]:
    ratio = (aspect_ratio or "9:16").strip().lower()
    if ratio == "16:9":
        return (1280, 720)
    if ratio == "1:1":
        return (1080, 1080)
    return (720, 1280)


def _ffmpeg_subtitles_filter(subtitle_path: str | None, *, aspect_ratio: str = "9:16") -> str:
    """Build a safe subtitles filter for local files, including Windows drive-letter paths."""
    width, height = _aspect_dimensions(aspect_ratio)
    base = f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2"
    if not subtitle_path:
        return base
    clean = subtitle_path.replace("\\", "/")
    clean = clean.replace(":", "\\:")
    return (
        f"{base},"
        f"subtitles='filename={clean}':force_style='Fontname=Arial,Fontsize=20,PrimaryColour=&H00FFFFFF,"
        "SecondaryColour=&H00000000,OutlineColour=&H000000,BackColour=&H00000000,"
        "Bold=0,Outline=2,Shadow=0,Alignment=2,MarginV=92,MarginL=40,MarginR=40,Encoding=1'"
    )


def render_scene_clip(scene: dict[str, Any], story_id: int, *, output_dir: str | Path | None = None, aspect_ratio: str = "9:16") -> str:
    if not _ffmpeg_available():
        raise VideoRenderError("ffmpeg is not installed or not on PATH.")
    image_path = scene.get("image_path")
    if not image_path:
        raise VideoRenderError(f"Scene {scene['scene_number']} has no generated image.")
    image_file = Path(image_path)
    if not image_file.exists():
        raise VideoRenderError(f"Scene {scene['scene_number']} image file is missing: {image_file}")
    if not scene.get("audio_path"):
        raise VideoRenderError(f"Scene {scene['scene_number']} has no generated audio.")
    audio_file = Path(scene["audio_path"])
    if not audio_file.exists():
        raise VideoRenderError(f"Scene {scene['scene_number']} audio file is missing: {audio_file}")

    out_dir = Path(output_dir) if output_dir is not None else story_dir("videos", story_id, create=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    output = out_dir / f"scene_{scene['scene_number']}.mp4"

    filters = _ffmpeg_subtitles_filter(scene.get("subtitle_path"), aspect_ratio=aspect_ratio)

    cmd = [
        "ffmpeg",
        "-y",
        "-loop", "1",
        "-framerate", "1",
        "-i", str(image_file),
        "-i", str(audio_file),
        "-vf", filters,
        "-shortest",
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-movflags", "+faststart",
        str(output),
    ]

    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise VideoRenderError(f"Scene {scene['scene_number']} render failed: {proc.stderr or proc.stdout or 'ffmpeg error'}")
    return str(output)


def render_story_video(story_id: int, *, chunk_mode: str = "single", chunk_size: int = 3,
                      title: str | None = None, description: str | None = None,
                      language: str | None = None, voice: str | None = None,
                      quality: str = "720p", chunks: int | None = None,
                      output_name: str | None = None, aspect_ratio: str = "9:16") -> list[str] | str:
    if chunks is not None:
        chunk_size = max(1, int(chunks))
    chunk_mode = (chunk_mode or "single").strip().lower()
    if chunk_mode == "split":
        split_size = max(1, int(chunk_size or 3))
    else:
        split_size = 1

    db = Database()
    scenes = ensure_story_scene_assets(db, story_id)
    if not scenes:
        raise VideoRenderError(f"Story {story_id} has no scenes to render.")

    clips: list[str] = []
    for scene in scenes:
        clip = render_scene_clip(scene, story_id, aspect_ratio=aspect_ratio)
        clips.append(clip)

    if chunk_mode.lower() == "split":
        chunked: list[list[str]] = []
        for idx in range(0, len(clips), split_size):
            chunked.append(clips[idx:idx + split_size])
        output_paths: list[str] = []
        for i, chunk in enumerate(chunked, start=1):
            text_file = story_dir("videos", story_id, create=True) / f"chunk_{i}.txt"
            with text_file.open("w", encoding="utf-8") as handle:
                for cp in chunk:
                    handle.write(f"file '{cp}'\n")
            out = story_dir("videos", story_id, create=True) / f"story_{story_id}_chunk_{i}.mp4"
            cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(text_file), "-c", "copy", str(out)]
            proc = subprocess.run(cmd, capture_output=True, text=True)
            if proc.returncode != 0:
                raise VideoRenderError(f"Chunk render failed: {proc.stderr or proc.stdout or 'ffmpeg error'}")
            output_paths.append(str(out))
        db.set_setting(f"video:{story_id}:last_mode", "split")
        return output_paths

    final_dir = story_dir("videos", story_id, create=True)
    final_name = output_name or f"story_{story_id}_final.mp4"
    text_file = final_dir / "story_concat.txt"
    with text_file.open("w", encoding="utf-8") as handle:
        for clip in clips:
            handle.write(f"file '{clip}'\n")
    final_output = final_dir / final_name
    cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(text_file), "-c", "copy", str(final_output)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise VideoRenderError(f"Final story render failed: {proc.stderr or proc.stdout or 'ffmpeg error'}")
    db.set_setting(f"video:{story_id}:last_path", str(final_output))
    db.set_setting(f"video:{story_id}:last_mode", "single")
    return str(final_output)
