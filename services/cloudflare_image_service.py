"""Cloudflare Workers AI image generation provider."""
from __future__ import annotations

import base64
import json
from pathlib import Path
from urllib import error, request

from config.settings import settings
from services.image_provider import ImageGenerationResult, ImageProvider
from services.storage_service import story_dir


class CloudflareImageService(ImageProvider):
    name = "cloudflare"

    def __init__(self, *, account_id: str | None = None, api_token: str | None = None,
                 model: str | None = None, timeout: int | None = None) -> None:
        self.account_id = (account_id or settings.cloudflare_account_id or "").strip()
        self.api_token = (api_token or settings.cloudflare_api_token or "").strip()
        self.model = (model or settings.image_model or "@cf/black-forest-labs/flux-1-schnell").strip()
        self.timeout = timeout or settings.image_timeout

    def validate_config(self) -> None:
        missing = []
        if not self.account_id:
            missing.append("CLOUDFLARE_ACCOUNT_ID")
        if not self.api_token:
            missing.append("CLOUDFLARE_API_TOKEN")
        if missing:
            raise ValueError(f"Missing Cloudflare settings: {', '.join(missing)}")

    def _run_url(self) -> str:
        return f"https://api.cloudflare.com/client/v4/accounts/{self.account_id}/ai/run/{self.model}"

    def _extract_image_payload(self, payload: object) -> tuple[str, dict]:
        if isinstance(payload, dict):
            if isinstance(payload.get("image"), str):
                return payload["image"], {k: v for k, v in payload.items() if k != "image"}
            if isinstance(payload.get("result"), dict):
                return self._extract_image_payload(payload["result"])[0], {k: v for k, v in payload.items() if k != "result"}
            if isinstance(payload.get("data"), str):
                return payload["data"], {}
        if isinstance(payload, str):
            return payload, {}
        raise RuntimeError("Cloudflare returned no image payload in the expected format.")

    def generate(self, prompt: str, *, steps: int = 8, story_id: int | None = None,
                 scene_number: int | None = None) -> ImageGenerationResult:
        self.validate_config()
        cleaned = (prompt or "").strip()
        if not cleaned:
            raise ValueError("Image generation prompt cannot be empty.")

        body = json.dumps({"prompt": cleaned, "steps": max(1, min(int(steps), 8))}).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self.api_token}",
            "Content-Type": "application/json",
        }

        req = request.Request(self._run_url(), data=body, headers=headers, method="POST")
        try:
            with request.urlopen(req, timeout=self.timeout) as response:
                raw = response.read().decode("utf-8")
        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Cloudflare image request failed ({exc.code}): {detail}") from exc
        except Exception as exc:  # pragma: no cover - network path
            raise RuntimeError(f"Cloudflare image request failed: {exc}") from exc

        try:
            data = json.loads(raw or "{}")
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"Cloudflare returned invalid JSON: {raw[:200]}") from exc

        if not data.get("success", False):
            errors = data.get("errors") or []
            msg = "; ".join(str(item) for item in errors) if errors else "Cloudflare rejected the image request"
            raise RuntimeError(msg)

        result = data.get("result")
        if isinstance(result, dict) and result.get("image") is None and "result" in result:
            result = result["result"]

        image_b64, metadata = self._extract_image_payload(result)
        if image_b64.startswith("data:image"):
            image_b64 = image_b64.split(",", 1)[1]

        raw_bytes = base64.b64decode(image_b64, validate=False)
        if not raw_bytes:
            raise RuntimeError("Cloudflare returned an empty image payload.")

        if raw_bytes.startswith(b"\x89PNG"):
            suffix = ".png"
        else:
            suffix = ".png"

        target_dir = story_dir("images", story_id, create=True) if story_id is not None else Path(settings.image_output_dir)
        target_dir.mkdir(parents=True, exist_ok=True)
        filename = f"scene_{scene_number}_{self.model.replace('/', '_').replace('@', '')}_{len(raw_bytes)}{suffix}" if scene_number is not None else f"cloudflare_{len(raw_bytes)}{suffix}"
        if story_id is not None and scene_number is not None:
            filename = f"scene_{scene_number}_{len(raw_bytes)}.png"
        target = target_dir / filename
        target.write_bytes(raw_bytes)

        return ImageGenerationResult(
            provider=self.name,
            model=self.model,
            prompt=cleaned,
            image_path=str(target),
            status="READY",
            metadata={"cloudflare_response": metadata},
        )
