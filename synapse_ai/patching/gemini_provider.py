from __future__ import annotations

import json
import os
from pathlib import Path
import ssl
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

try:
    import certifi
except ImportError:  # pragma: no cover - optional runtime dependency
    certifi = None


def _load_project_env() -> None:
    """Load simple KEY=VALUE settings from this project's .env if present."""
    env_path = Path(__file__).resolve().parents[2] / ".env"
    if not env_path.is_file():
        return
    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        name, value = stripped.split("=", 1)
        name = name.strip()
        value = value.strip().strip('"').strip("'")
        if name and value:
            os.environ.setdefault(name, value)


_load_project_env()


class GeminiProviderError(RuntimeError):
    """Raised when Gemini cannot generate a proposal."""


def _extract_gemini_text(payload: dict[str, Any]) -> str:
    candidates = payload.get("candidates", [])
    if not isinstance(candidates, list):
        return ""
    fragments: list[str] = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        content = candidate.get("content", {})
        if not isinstance(content, dict):
            continue
        parts = content.get("parts", [])
        if not isinstance(parts, list):
            continue
        for part in parts:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                fragments.append(part["text"])
    return "\n".join(fragments).strip()


def generate_gemini_proposal(
    prompt: str,
    *,
    api_key: str | None = None,
    model: str | None = None,
    timeout: int = 120,
) -> str:
    """Request a review-only proposal from Gemini's generateContent API."""
    try:
        timeout = int(os.environ.get("SYNAPSE_AI_TIMEOUT_SECONDS", timeout))
    except ValueError:
        raise GeminiProviderError("SYNAPSE_AI_TIMEOUT_SECONDS must be an integer.")
    key = api_key or os.environ.get("GEMINI_API_KEY")
    selected_model = model or os.environ.get("SYNAPSE_AI_MODEL")
    if not key:
        raise GeminiProviderError("GEMINI_API_KEY is not configured.")
    if not selected_model:
        raise GeminiProviderError("SYNAPSE_AI_MODEL is not configured.")
    if not prompt.strip():
        raise GeminiProviderError("Cannot generate a proposal from an empty prompt.")

    endpoint = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{selected_model}:generateContent"
    )
    body = json.dumps(
        {"contents": [{"role": "user", "parts": [{"text": prompt}]}]}
    ).encode("utf-8")
    request = Request(
        endpoint,
        data=body,
        headers={
            "x-goog-api-key": key,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    ssl_context = (
        ssl.create_default_context(cafile=certifi.where())
        if certifi is not None
        else ssl.create_default_context()
    )
    last_error: Exception | None = None
    for attempt in range(2):
        try:
            with urlopen(request, timeout=timeout, context=ssl_context) as response:
                payload = json.loads(response.read().decode("utf-8"))
            break
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            raise GeminiProviderError(
                f"Gemini returned HTTP {exc.code}: {detail}"
            ) from exc
        except (URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            last_error = exc
            if attempt == 0:
                time.sleep(2)
    else:
        raise GeminiProviderError(f"Gemini request failed after retry: {last_error}") from last_error

    if not isinstance(payload, dict):
        raise GeminiProviderError("Gemini returned an unexpected response.")
    text = _extract_gemini_text(payload)
    if not text:
        raise GeminiProviderError("Gemini returned no proposal text.")
    return text
