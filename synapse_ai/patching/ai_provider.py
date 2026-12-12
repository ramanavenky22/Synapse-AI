from __future__ import annotations

import json
import os
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class AIProviderError(RuntimeError):
    """Raised when the configured AI provider cannot generate a proposal."""


def _extract_response_text(payload: dict[str, Any]) -> str:
    direct = payload.get("output_text")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()

    fragments: list[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            text = value.get("text")
            if isinstance(text, str) and text.strip():
                fragments.append(text)
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(payload.get("output", payload))
    return "\n".join(fragments).strip()


def generate_patch_proposal(
    prompt: str,
    *,
    api_key: str | None = None,
    model: str | None = None,
    timeout: int = 120,
) -> str:
    """Request a review-only proposal from the OpenAI Responses API.

    The function returns model text only. It never applies a diff or writes a
    repository file. Credentials and model selection come from arguments or
    ``OPENAI_API_KEY`` / ``SYNAPSE_AI_MODEL`` environment variables.
    """
    key = api_key or os.environ.get("OPENAI_API_KEY")
    selected_model = model or os.environ.get("SYNAPSE_AI_MODEL")
    if not key:
        raise AIProviderError("OPENAI_API_KEY is not configured.")
    if not selected_model:
        raise AIProviderError("SYNAPSE_AI_MODEL is not configured.")
    if not prompt.strip():
        raise AIProviderError("Cannot generate a proposal from an empty prompt.")

    body = json.dumps({"model": selected_model, "input": prompt}).encode("utf-8")
    request = Request(
        "https://api.openai.com/v1/responses",
        data=body,
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        raise AIProviderError(f"AI provider returned HTTP {exc.code}: {detail}") from exc
    except (URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise AIProviderError(f"AI provider request failed: {exc}") from exc

    if not isinstance(payload, dict):
        raise AIProviderError("AI provider returned an unexpected response.")
    text = _extract_response_text(payload)
    if not text:
        raise AIProviderError("AI provider returned no proposal text.")
    return text
