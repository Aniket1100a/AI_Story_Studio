"""Thin wrapper around the official google-genai SDK.

- Structured output: asks Gemini for JSON and validates it with Pydantic, retrying
  with the validation error appended when the model returns malformed data.
- Never switches models or services silently. A quota error is reported to the
  caller as GeminiQuotaExceeded; it is not retried and no paid fallback is used.
"""
from __future__ import annotations

import logging
import time
from typing import Callable, TypeVar

from pydantic import BaseModel, ValidationError

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


class GeminiError(RuntimeError):
    """Generic Gemini failure."""


class GeminiNotConfigured(GeminiError):
    """No API key is available."""


class GeminiQuotaExceeded(GeminiError):
    """HTTP 429 / RESOURCE_EXHAUSTED from the API."""


class GeminiResponseError(GeminiError):
    """The model kept returning data that failed validation."""


class GeminiService:
    def __init__(self, api_key: str, model: str, *,
                 on_request: Callable[[str], None] | None = None,
                 max_validation_attempts: int = 3,
                 max_transient_retries: int = 2,
                 temperature: float = 0.9) -> None:
        if not api_key or not api_key.strip():
            raise GeminiNotConfigured(
                "GEMINI_API_KEY is not set. Add it to your .env file "
                "(get a key at https://aistudio.google.com/apikey).")
        from google import genai  # imported lazily so tests run without the SDK
        self._genai = genai
        self._client = genai.Client(api_key=api_key)
        self.model = model
        self._on_request = on_request
        self.max_validation_attempts = max_validation_attempts
        self.max_transient_retries = max_transient_retries
        self.temperature = temperature

    # ------------------------------------------------------------------ raw
    def _generate_text(self, prompt: str, system_instruction: str | None,
                       schema: type[BaseModel] | None) -> str:
        from google.genai import errors, types

        config_kwargs: dict = {"temperature": self.temperature}
        if system_instruction:
            config_kwargs["system_instruction"] = system_instruction
        if schema is not None:
            config_kwargs["response_mime_type"] = "application/json"
            config_kwargs["response_schema"] = schema

        for attempt in range(self.max_transient_retries + 1):
            try:
                if self._on_request:
                    self._on_request(self.model)
                resp = self._client.models.generate_content(
                    model=self.model, contents=prompt,
                    config=types.GenerateContentConfig(**config_kwargs))
                text = resp.text
                if not text:
                    raise GeminiError("Gemini returned an empty response "
                                      "(it may have been blocked by safety filters).")
                return text
            except errors.APIError as exc:
                code = getattr(exc, "code", None)
                if code == 429:
                    raise GeminiQuotaExceeded(
                        "Gemini API quota or rate limit reached (HTTP 429). Wait and "
                        "try again, or check your limits in Google AI Studio. "
                        "No paid fallback was used.") from exc
                if code in (500, 503) and attempt < self.max_transient_retries:
                    delay = 2 ** (attempt + 1)
                    log.warning("Gemini %s error, retrying in %ss", code, delay)
                    time.sleep(delay)
                    continue
                if code == 404:
                    raise GeminiError(
                        f"Model '{self.model}' was not found or is no longer available to "
                        "your key. Change the model on the Settings page (or GEMINI_MODEL in "
                        f".env). Details: {exc}") from exc
                raise GeminiError(f"Gemini API error {code}: {exc}") from exc
        raise GeminiError("Gemini request failed after retries.")  # pragma: no cover

    # ----------------------------------------------------------- structured
    def generate_structured(self, prompt: str, schema: type[T],
                            system_instruction: str | None = None) -> T:
        """Return a validated instance of `schema`."""
        current = prompt
        last_error = ""
        for attempt in range(1, self.max_validation_attempts + 1):
            text = self._generate_text(current, system_instruction, schema)
            try:
                return schema.model_validate_json(_strip_fences(text))
            except ValidationError as exc:
                last_error = str(exc)
                log.warning("Gemini output failed validation (attempt %s): %s", attempt, exc)
                current = (f"{prompt}\n\nYour previous reply was invalid JSON for the "
                           f"required schema. Fix these problems and return the complete "
                           f"JSON again:\n{last_error[:1500]}")
        raise GeminiResponseError(
            f"Gemini did not return valid structured data after "
            f"{self.max_validation_attempts} attempts. Last error: {last_error[:500]}")

    def ping(self) -> str:
        """Single minimal request used by the 'Test connection' button."""
        return self._generate_text("Reply with the single word: OK", None, None).strip()


def _strip_fences(text: str) -> str:
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else t
        if t.rstrip().endswith("```"):
            t = t.rstrip()[:-3]
    return t.strip()
