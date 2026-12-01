"""Pydantic models: user request, and the structured story Gemini must return."""
from __future__ import annotations

import hashlib
import re

from pydantic import BaseModel, Field, field_validator, model_validator

CATEGORIES = [
    "Horror", "Mystery", "Suspense", "Fantasy", "Emotional stories",
    "Motivational stories", "Mythological stories", "Historical stories",
    "Comedy", "Science fiction", "Moral stories", "Adventure",
]
LANGUAGES = ["Hindi", "English", "Marathi", "Mixed Hindi-English"]
DURATION_PRESETS = {
    "30 seconds": 30, "45 seconds": 45, "60 seconds": 60,
    "90 seconds": 90, "2 minutes": 120,
}
VISUAL_STYLES = [
    "Cinematic realistic", "3D animation", "Anime", "Cartoon",
    "Dark cinematic", "Fantasy", "Documentary", "Storybook illustration",
    "2D Stickman Flat Vector",
]

VISUAL_STYLE_GUIDANCE = {
    "2D Stickman Flat Vector": (
        "clean 2D stickman characters with simple round heads, straight-line bodies and limbs, "
        "bold outlines, minimal facial details, flat solid-colour shapes, and a polished modern "
        "flat-vector illustration composition"
    ),
}
PLATFORMS = ["YouTube", "Facebook", "Instagram"]


class StoryRequest(BaseModel):
    prompt: str = Field(min_length=5)
    title: str = ""
    category: str = "Mystery"
    language: str = "Hindi"
    audience: str = "General audience"
    duration_seconds: int = Field(default=60, ge=10, le=600)
    story_style: str = ""
    narration_style: str = ""
    visual_style: str = "Cinematic realistic"
    platforms: list[str] = Field(default_factory=list)

    def fingerprint(self) -> str:
        """Stable hash used to warn about duplicate generation requests."""
        norm = "|".join([
            re.sub(r"\s+", " ", self.prompt.strip().lower()),
            self.category.lower(), self.language.lower(),
            str(self.duration_seconds), self.visual_style.lower(),
        ])
        return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:32]


class StoryCharacter(BaseModel):
    name: str
    role: str = ""
    description: str  # detailed, reusable visual description


class StoryScene(BaseModel):
    scene_number: int = 0
    duration_seconds: float = 6.0
    narration: str
    dialogue: str = ""
    characters: list[str] = Field(default_factory=list)
    environment: str = ""
    camera_angle: str = ""
    lighting: str = ""
    visual_prompt: str
    sound_effects: list[str] = Field(default_factory=list)
    transition: str = "cut"

    @field_validator("duration_seconds")
    @classmethod
    def _positive_duration(cls, v: float) -> float:
        return float(v) if v and v > 0 else 5.0

    @field_validator("narration", "visual_prompt")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("must not be empty")
        return v.strip()


class StoryResult(BaseModel):
    title: str
    hook: str
    characters: list[StoryCharacter] = Field(default_factory=list)
    scenes: list[StoryScene]
    ending_twist: str = ""
    video_description: str = ""
    hashtags: list[str] = Field(default_factory=list)
    thumbnail_prompt: str = ""

    @field_validator("hashtags", mode="before")
    @classmethod
    def _norm_tags(cls, tags):
        """Accept ['#a', '#b'] and also a single item like '#a #b, #c'."""
        if isinstance(tags, str):
            tags = [tags]
        out: list[str] = []
        for item in tags or []:
            item = str(item).strip()
            parts = item.split("#") if "#" in item else item.split(",")
            for part in parts:
                tag = re.sub(r"\s+", "", part.strip(" ,;"))
                if tag and f"#{tag}" not in out:
                    out.append(f"#{tag}")
        return out

    @model_validator(mode="after")
    def _check_scenes(self) -> "StoryResult":
        if not self.scenes:
            raise ValueError("story must contain at least one scene")
        for i, scene in enumerate(self.scenes, start=1):
            scene.scene_number = i  # always sequential, regardless of model output
        return self

    @property
    def script(self) -> str:
        """Full narration script, derived from the scenes so it can never drift."""
        return "\n".join(s.narration for s in self.scenes)

    def total_duration(self) -> float:
        return sum(s.duration_seconds for s in self.scenes)

    def duration_warning(self, target_seconds: int, tolerance: float = 0.25) -> str | None:
        total = self.total_duration()
        if abs(total - target_seconds) > target_seconds * tolerance:
            return (f"Scene durations add up to {total:.0f}s, which is more than "
                    f"{int(tolerance * 100)}% away from the requested {target_seconds}s.")
        return None

    def unknown_character_refs(self) -> list[str]:
        known = {c.name.strip().lower() for c in self.characters}
        missing: list[str] = []
        for s in self.scenes:
            for name in s.characters:
                if name.strip().lower() not in known and name not in missing:
                    missing.append(name)
        return missing
