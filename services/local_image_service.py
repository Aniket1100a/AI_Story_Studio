"""Local-only image provider used as a clear fallback when remote generation is unavailable."""
from __future__ import annotations

from services.image_provider import ImageGenerationResult, ImageProvider


class LocalImageService(ImageProvider):
    name = "local"

    def validate_config(self) -> None:
        return None

    def generate(self, prompt: str, *, steps: int = 8, story_id: int | None = None,
                 scene_number: int | None = None) -> ImageGenerationResult:
        raise RuntimeError("Local image generation is not supported. Upload an image to the scene instead.")
