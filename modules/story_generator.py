"""Turns a StoryRequest into a validated StoryResult using Gemini."""
from __future__ import annotations

import logging
from typing import Protocol, TypeVar

from pydantic import BaseModel

from database.models import (
    StoryRequest, StoryResult, StoryScene, VISUAL_STYLE_GUIDANCE,
)

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)

SYSTEM_INSTRUCTION = (
    "You are an award-winning short-form video storyteller. You write original, "
    "gripping stories for vertical videos (Shorts/Reels). You never copy existing "
    "stories, films or characters, and you avoid clichéd structures. You always "
    "answer with JSON that matches the requested schema exactly."
)

LANGUAGE_GUIDE = {
    "Hindi": ("Hindi in Devanagari script. Use natural, spoken, conversational Hindi with "
              "everyday idioms; never a word-for-word translation of English."),
    "Marathi": ("Marathi in Devanagari script. Use natural, spoken Marathi with local "
                "idioms and cultural references; never a word-for-word translation."),
    "English": "natural, conversational English suited to spoken narration.",
    "Mixed Hindi-English": ("Hinglish as young Indian audiences speak it: Hindi in "
                            "Devanagari script with common English words kept in Latin "
                            "script. Keep it natural, not forced."),
}
# Approximate spoken words per second, used only to size the narration.
WORDS_PER_SECOND = {"English": 2.4, "Hindi": 2.2, "Marathi": 2.0, "Mixed Hindi-English": 2.2}


class StructuredLLM(Protocol):
    model: str

    def generate_structured(self, prompt: str, schema: type[T],
                            system_instruction: str | None = None) -> T: ...


def _language_rules(language: str) -> str:
    desc = LANGUAGE_GUIDE.get(
        language, f"natural, conversational {language}; never a literal translation.")
    return (f"Write title, narration, dialogue, video_description and hashtags in {desc} "
            "All visual_prompt, thumbnail_prompt, environment, camera_angle, lighting "
            "and character description fields must be written in English, because they "
            "are used by image generators.")


def _visual_style_rules(style: str) -> str:
    return VISUAL_STYLE_GUIDANCE.get(style, f"{style} style")


def scene_count_for(duration_seconds: int) -> int:
    return max(3, round(duration_seconds / 7))


def build_story_prompt(req: StoryRequest) -> str:
    n = scene_count_for(req.duration_seconds)
    wps = WORDS_PER_SECOND.get(req.language, 2.2)
    words = int(req.duration_seconds * wps)
    style_rules = _visual_style_rules(req.visual_style)
    lines = [
        "Create an original short-form video story.",
        f"Idea from the user: {req.prompt.strip()}",
        f"Category: {req.category}",
        f"Target audience: {req.audience}",
        f"Total video length: {req.duration_seconds} seconds.",
        f"Visual style for every image: {req.visual_style} — {style_rules}.",
    ]
    if req.title.strip():
        lines.append(f"Use this title (translated naturally if needed): {req.title.strip()}")
    if req.story_style.strip():
        lines.append(f"Story style: {req.story_style.strip()}")
    if req.narration_style.strip():
        lines.append(f"Narration style: {req.narration_style.strip()}")
    lines += [
        "", "LANGUAGE", _language_rules(req.language),
        "", "REQUIREMENTS",
        f"- Use about {n} scenes. Scene duration_seconds values must add up to "
        f"{req.duration_seconds} (within a few seconds).",
        f"- Total narration should be roughly {words} words so it can be spoken within "
        f"{req.duration_seconds} seconds. Each scene's narration must fit its duration.",
        "- Open with a strong hook in the first 3 seconds; end with a satisfying ending or twist.",
        "- No filler. Every scene must move the story forward.",
        "- Define every recurring character once in `characters` with a detailed, fixed "
        "visual description (age appearance, face, hairstyle, clothing, colours).",
        "- In each scene list the character names present in `characters`, and copy the "
        "key visual details of those characters into that scene's `visual_prompt` so "
        "images stay consistent. Keep the same setting details across scenes.",
        "- visual_prompt must be a self-contained image prompt (subject, action, setting, "
        f"mood, {req.visual_style} style: {style_rules}). No text, captions or logos inside the image.",
        "- thumbnail_prompt must use the same visual style and remain suitable for a vertical video cover.",
        "- sound_effects: short suggestions per scene. transition: one of "
        "cut, fade, dissolve, whip-pan, zoom.",
        "- hashtags: 5 to 8 relevant tags, each as its own array item starting with #. thumbnail_prompt: one striking image prompt.",
        "- `hook` is the opening line; `ending_twist` summarises the ending or twist.",
    ]
    return "\n".join(lines)


def generate_story(req: StoryRequest, llm: StructuredLLM) -> StoryResult:
    result = llm.generate_structured(build_story_prompt(req), StoryResult, SYSTEM_INSTRUCTION)
    warn = result.duration_warning(req.duration_seconds)
    if warn:
        log.warning(warn)
    return result


def build_scene_prompt(req: StoryRequest, story: StoryResult, scene_number: int,
                       instruction: str = "") -> str:
    target = next(s for s in story.scenes if s.scene_number == scene_number)
    chars = "\n".join(f"- {c.name} ({c.role}): {c.description}" for c in story.characters)
    context = "\n".join(
        f"Scene {s.scene_number} ({s.duration_seconds:.0f}s): {s.narration}"
        for s in story.scenes)
    lines = [
        f"Rewrite scene {scene_number} of this short video story. Keep the story "
        "consistent with the scenes before and after it.",
        f"Title: {story.title}",
        f"Language rules: {_language_rules(req.language)}",
        f"Visual style: {req.visual_style} — {_visual_style_rules(req.visual_style)}",
        "", "Characters (reuse these visual details exactly):", chars or "(none defined)",
        "", "All scenes:", context,
        "", f"Current scene {scene_number} to replace:", target.model_dump_json(indent=2),
        "", f"Keep duration_seconds near {target.duration_seconds:.0f} and "
        f"scene_number = {scene_number}. Return only this one scene.",
    ]
    if instruction.strip():
        lines.append(f"User instruction for the new version: {instruction.strip()}")
    else:
        lines.append("Make it a fresh alternative version of the same story beat.")
    return "\n".join(lines)


def regenerate_scene(req: StoryRequest, story: StoryResult, scene_number: int,
                     llm: StructuredLLM, instruction: str = "") -> StoryScene:
    prompt = build_scene_prompt(req, story, scene_number, instruction)
    scene = llm.generate_structured(prompt, StoryScene, SYSTEM_INSTRUCTION)
    scene.scene_number = scene_number
    return scene
