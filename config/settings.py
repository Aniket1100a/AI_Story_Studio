"""Application settings loaded from environment variables / .env.

Secrets (API keys) live only in the environment, never in the database.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=False)


def _path(env_name: str, default: Path) -> Path:
    raw = os.getenv(env_name)
    if not raw:
        return default
    p = Path(raw)
    return p if p.is_absolute() else BASE_DIR / p


@dataclass(frozen=True)
class Settings:
    base_dir: Path
    storage_dir: Path
    db_path: Path
    log_dir: Path
    gemini_api_key: str
    gemini_model: str
    cloudflare_account_id: str
    cloudflare_api_token: str
    image_provider: str
    image_model: str
    image_generation_enabled: bool
    image_max_retries: int
    image_timeout: int
    image_output_dir: Path
    timezone: str
    log_level: str

    @property
    def has_gemini_key(self) -> bool:
        return bool(self.gemini_api_key.strip())


def load_settings() -> Settings:
    storage = _path("STORAGE_DIR", BASE_DIR / "storage")
    gemini_key = os.getenv("GEMINI_API_KEY")
    if gemini_key is None:
        gemini_key = os.getenv("GOOGLE_API_KEY") or ""
    image_output_dir = _path("IMAGE_OUTPUT_DIR", storage / "images")
    return Settings(
        base_dir=BASE_DIR,
        storage_dir=storage,
        db_path=_path("DATABASE_PATH", storage / "ai_story_studio.db"),
        log_dir=BASE_DIR / "logs",
        gemini_api_key=(gemini_key or "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip() or "gemini-3.8-flash",
        cloudflare_account_id=(os.getenv("CLOUDFLARE_ACCOUNT_ID") or "").strip(),
        cloudflare_api_token=(os.getenv("CLOUDFLARE_API_TOKEN") or "").strip(),
        image_provider=(os.getenv("IMAGE_PROVIDER") or "cloudflare").strip() or "cloudflare",
        image_model=(os.getenv("IMAGE_MODEL") or "@cf/black-forest-labs/flux-1-schnell").strip() or "@cf/black-forest-labs/flux-1-schnell",
        image_generation_enabled=(os.getenv("IMAGE_GENERATION_ENABLED", "true").strip().lower() in {"1", "true", "yes", "on"}),
        image_max_retries=int(os.getenv("IMAGE_MAX_RETRIES", "2") or "2"),
        image_timeout=int(os.getenv("IMAGE_TIMEOUT", "180") or "180"),
        image_output_dir=image_output_dir,
        timezone=os.getenv("APP_TIMEZONE", "Asia/Kolkata"),
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
    )


settings = load_settings()
