"""Image provider abstraction for Cloudflare and local fallback."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class ImageGenerationResult:
    provider: str
    model: str
    prompt: str
    image_path: str | None
    status: str = "READY"
    error_message: str | None = None
    metadata: dict | None = None


class ImageProvider(ABC):
    name: str = "base"

    @abstractmethod
    def validate_config(self) -> None:
        """Raise a clear error if required settings are missing or invalid."""

    @abstractmethod
    def generate(self, prompt: str, *, steps: int = 8, story_id: int | None = None,
                 scene_number: int | None = None) -> ImageGenerationResult:
        """Generate and return a saved image path and metadata."""
