"""Character reference extraction and reusable scene prompts."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from database.models import StoryCharacter, StoryResult


@dataclass(frozen=True)
class CharacterReference:
    name: str
    role: str
    description: str
    reference_asset: str | None = None


class CharacterReferenceManager:
    """Build reusable character references for scene-level prompts."""

    @staticmethod
    def extract_profiles(result: StoryResult) -> list[CharacterReference]:
        refs: list[CharacterReference] = []
        seen: set[str] = set()
        for ch in result.characters:
            key = ch.name.strip().lower()
            if not key or key in seen:
                continue
            seen.add(key)
            refs.append(
                CharacterReference(
                    name=ch.name.strip(),
                    role=ch.role.strip(),
                    description=ch.description.strip(),
                )
            )
        return refs

    @staticmethod
    def map_by_name(characters: Iterable[StoryCharacter] | Iterable[CharacterReference]) -> dict[str, CharacterReference]:
        out: dict[str, CharacterReference] = {}
        for ch in characters:
            key = str(getattr(ch, "name", "")).strip().lower()
            if key:
                out[key] = CharacterReference(
                    name=getattr(ch, "name", "").strip(),
                    role=getattr(ch, "role", "").strip(),
                    description=getattr(ch, "description", "").strip(),
                    reference_asset=getattr(ch, "reference_asset", None),
                )
        return out

    @staticmethod
    def build_scene_prompt(scene, story_result: StoryResult, refs: dict[str, CharacterReference]) -> str:
        base = scene.visual_prompt.strip()
        detail_bits: list[str] = []
        for name in getattr(scene, "characters", []) or []:
            ref = refs.get(name.strip().lower())
            if ref:
                detail_bits.append(f"{ref.name}: {ref.description}")
        if not detail_bits:
            return base
        return f"{base}. Character consistency: " + "; ".join(detail_bits) + ". Keep the characters visually consistent."
