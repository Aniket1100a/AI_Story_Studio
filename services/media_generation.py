"""Phase 2 media generation helpers.

This module keeps all asset generation local-first and never silently swaps to paid APIs.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from config.settings import settings
from database.database import Database
from services.cloudflare_image_service import CloudflareImageService
from services.storage_service import story_dir


class MediaGenerationError(RuntimeError):
    """Base error for media generation failures."""


class QuotaExceededError(MediaGenerationError):
    """Raised when API quotas or available free allowance have been exhausted."""


class NetworkFailureError(MediaGenerationError):
    """Raised when the network or a remote service is unavailable."""


class UnsupportedLanguageError(MediaGenerationError):
    """Raised when a language or voice is not supported."""


@dataclass
class SceneAssetStatus:
    scene_number: int
    image_path: str | None = None
    image_status: str = "PENDING"
    image_error: str | None = None
    audio_path: str | None = None
    audio_status: str = "PENDING"
    audio_error: str | None = None
    subtitle_path: str | None = None
    subtitle_status: str = "PENDING"
    subtitle_error: str | None = None


@dataclass
class MediaPipelineResult:
    story_id: int
    scene_status: list[SceneAssetStatus] = field(default_factory=list)
    generation_log: list[str] = field(default_factory=list)


def safe_asset_name(story_id: int, scene_number: int, kind: str, suffix: str = "") -> str:
    token = hashlib.sha1(f"story_{story_id}_scene_{scene_number}_{kind}_{suffix}".encode("utf-8")).hexdigest()[:12]
    return f"story_{story_id}_scene_{scene_number}_{kind}_{token}{suffix}"


def save_uploaded_image(story_id: int, source_path: str | os.PathLike[str], scene_number: int | None = None) -> str:
    src = Path(source_path)
    if not src.exists():
        raise FileNotFoundError(f"Image upload not found: {src}")
    target_dir = story_dir("images", int(story_id), create=True)
    stem = src.stem
    if scene_number is not None:
        name = f"scene_{scene_number}_{stem}.png"
    else:
        name = f"{stem}_{hashlib.sha1(str(src).encode('utf-8')).hexdigest()[:8]}.png"
    target = target_dir / name
    shutil.copy2(src, target)
    return str(target)


def _build_image_provider() -> Any:
    """Return the configured image provider or the Cloudflare implementation."""
    provider_name = (settings.image_provider or "cloudflare").strip().lower()
    if provider_name == "cloudflare":
        return CloudflareImageService()
    if provider_name == "local":
        from services.local_image_service import LocalImageService
        return LocalImageService()
    return CloudflareImageService()


def generate_scene_image_from_prompt(story_id: int, scene_number: int, prompt: str, *, fallback_to_upload: bool = True) -> str | None:
    """Generate a local image via the configured image provider. Falls back to local upload only if configured and no provider is available."""
    target_dir = story_dir("images", story_id, create=True)
    payload = (prompt or "").strip()
    filename = f"scene_{scene_number}_{hashlib.sha1(payload.encode('utf-8')).hexdigest()[:12]}.png"
    target = target_dir / filename
    if target.exists():
        db = Database()
        db.set_scene_asset(story_id, scene_number, "image", str(target), status="READY")
        return str(target)

    provider = _build_image_provider()
    try:
        provider.validate_config()
        result = provider.generate(payload, story_id=story_id, scene_number=scene_number)
        if result and result.image_path:
            image_file = Path(result.image_path)
            if not image_file.exists():
                raise MediaGenerationError(f"Image generation returned a missing file path: {result.image_path}")
            db = Database()
            db.set_scene_asset(story_id, scene_number, "image", str(image_file), status="READY")
            return str(image_file)
        if fallback_to_upload:
            return None
        raise MediaGenerationError(f"{provider.name.title()} image generation did not return a saved file.")
    except Exception as exc:  # noqa: BLE001
        if fallback_to_upload:
            return None
        raise MediaGenerationError(
            f"Image generation is unavailable with the configured provider '{settings.image_provider}'. "
            f"Use a valid Cloudflare token or upload a local image instead. Last error: {exc}"
        ) from exc

    if fallback_to_upload:
        return None
    raise MediaGenerationError("Image generation did not produce a file. Upload a local scene image instead.")


def list_available_voices(language: str) -> list[str]:
    voice_map = {
        "English": ["en-US-AriaNeural", "en-US-GuyNeural", "en-GB-SoniaNeural"],
        "Hindi": ["hi-IN-NehaNeural", "hi-IN-SwaraNeural"],
        "Marathi": ["mr-IN-AarohiNeural", "mr-IN-ManasiNeural"],
    }
    return voice_map.get(language, [])


def edge_tts_available() -> bool:
    return shutil.which("edge-tts") is not None


def generate_scene_audio(story_id: int, scene_number: int, narration: str, language: str, voice: str | None = None, *, preview: bool = False) -> str:
    language = (language or "English").strip()
    if language not in {"English", "Hindi", "Marathi"}:
        raise UnsupportedLanguageError(f"Unsupported language '{language}'. Supported: English, Hindi, Marathi.")
    voices = list_available_voices(language)
    if not voices:
        raise UnsupportedLanguageError(f"No voices are available for {language}.")
    selected_voice = voice or voices[0]
    if selected_voice not in voices:
        raise UnsupportedLanguageError(f"Voice '{selected_voice}' is not supported for {language}.")
    if not edge_tts_available():
        raise MediaGenerationError("Edge TTS is not installed; install 'edge-tts' or 'edge-tts --help' to enable narration generation.")
    target_dir = story_dir("audio", story_id, create=True)
    output = target_dir / safe_asset_name(story_id, scene_number, "audio", ".mp3")
    wav = target_dir / safe_asset_name(story_id, scene_number, "audio", ".wav")
    cmd = ["edge-tts", "--voice", selected_voice, "--text", narration, "--write-media", str(wav)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise MediaGenerationError(f"Edge TTS failed for scene {scene_number}: {proc.stderr or proc.stdout or 'unknown error'}")
    if shutil.which("ffmpeg"):
        subprocess.run(["ffmpeg", "-y", "-i", str(wav), "-vn", "-ar", "22050", "-ac", "1", str(output)], check=True, capture_output=True)
        wav.unlink(missing_ok=True)
    else:
        output = wav
    db = Database()
    db.set_scene_asset(story_id, scene_number, "audio", str(output), status="READY")
    return str(output)


def _format_timestamp(seconds: float) -> str:
    secs = max(0.0, float(seconds))
    total_ms = int(round((secs - int(secs)) * 1000))
    mm, ss = divmod(int(secs), 60)
    hh = int(mm // 60)
    mm = int(mm % 60)
    return f"{hh:02d}:{mm:02d}:{ss:02d},{total_ms:03d}"


def calculate_subtitle_timing(narration: str, *, base_start: float = 0.0, max_duration: float = 5.0) -> list[tuple[float, float, str]]:
    words = narration.split()
    if not words:
        return []
    chunks: list[tuple[float, float, str]] = []
    start = float(base_start)
    remaining = words[:]
    while remaining:
        chunk_size = min(len(remaining), 7)
        segment = " ".join(remaining[:chunk_size])
        duration = max(1.5, min(max_duration, len(segment.split()) / 2.8))
        end = start + duration
        chunks.append((start, end, segment))
        start = end
        remaining = remaining[chunk_size:]
    return chunks


def generate_scene_subtitles(story_id: int, scene_number: int, narration: str, language: str = "English") -> str:
    target_dir = story_dir("audio", story_id, create=True)
    path = target_dir / f"scene_{scene_number}_{hashlib.sha1(narration.encode('utf-8')).hexdigest()[:8]}.srt"
    cues = calculate_subtitle_timing(narration)
    lines: list[str] = []
    for idx, (start, end, text) in enumerate(cues, start=1):
        lines.extend([
            str(idx),
            f"{_format_timestamp(start)} --> {_format_timestamp(end)}",
            text,
            "",
        ])
    text = "\n".join(lines)
    path.write_text(text, encoding="utf-8")
    db = Database()
    db.set_scene_asset(story_id, scene_number, "subtitle", str(path), status="READY")
    return str(path)


def scene_asset_summary(db: Database, story_id: int) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for scene in db.get_scenes(story_id):
        out.append({
            "scene_number": scene["scene_number"],
            "image_path": scene.get("asset_path"),
            "audio_path": None,
            "subtitle_path": None,
            "status": "READY" if scene.get("asset_path") else "PENDING",
        })
    return out
