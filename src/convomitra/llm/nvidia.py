"""NVIDIA hosted chat-completions adapter using the standard library."""

from __future__ import annotations

import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

DEFAULT_NVIDIA_MODEL = "nvidia/nemotron-3-ultra-550b-a55b"
DEFAULT_NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"


class NvidiaAPIError(RuntimeError):
    """Raised when NVIDIA cannot return a usable final completion."""


class NvidiaNemotronTextGenerator:
    """Generate structured completions through NVIDIA's OpenAI-compatible API."""

    def __init__(
        self,
        *,
        model: str = DEFAULT_NVIDIA_MODEL,
        api_key: str | None = None,
        base_url: str = DEFAULT_NVIDIA_BASE_URL,
        timeout_seconds: float = 120.0,
        max_tokens: int = 2048,
        temperature: float = 0.4,
        enable_thinking: bool = False,
    ) -> None:
        resolved_key = api_key or os.environ.get("NVIDIA_API_KEY")
        if not isinstance(resolved_key, str) or not resolved_key.strip():
            raise ValueError(
                "NVIDIA_API_KEY is required. Set it in the environment; never put it in source."
            )
        if not isinstance(model, str) or not model.strip():
            raise ValueError("model must be a non-empty string.")
        if not isinstance(base_url, str) or not base_url.startswith(("http://", "https://")):
            raise ValueError("base_url must be an HTTP(S) URL.")
        if (
            isinstance(timeout_seconds, bool)
            or not isinstance(timeout_seconds, (int, float))
            or timeout_seconds <= 0
        ):
            raise ValueError("timeout_seconds must be positive.")
        if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens < 1:
            raise ValueError("max_tokens must be a positive integer.")
        if (
            isinstance(temperature, bool)
            or not isinstance(temperature, (int, float))
            or not 0 <= temperature <= 1
        ):
            raise ValueError("temperature must be between 0 and 1.")
        if not isinstance(enable_thinking, bool):
            raise ValueError("enable_thinking must be a boolean.")

        self.model = model.strip()
        self.api_key = resolved_key.strip()
        self.endpoint = base_url.rstrip("/") + "/chat/completions"
        self.timeout_seconds = float(timeout_seconds)
        self.max_tokens = max_tokens
        self.temperature = float(temperature)
        self.enable_thinking = enable_thinking

    def generate(self, prompt: str) -> str:
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("prompt must be a non-empty string.")

        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "stream": False,
            # Hosted Nemotron Ultra does not advertise structured-output support.
            # Ask for JSON in the prompt and validate it in ConversationEngine.
            "reasoning_effort": "high" if self.enable_thinking else "none",
        }
        request = Request(
            self.endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                result = json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
            raise NvidiaAPIError(
                "NVIDIA request failed or returned invalid JSON; credentials and response "
                "details were not included."
            ) from exc

        if not isinstance(result, dict):
            raise NvidiaAPIError("NVIDIA returned an invalid response object.")
        choices = result.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise NvidiaAPIError("NVIDIA returned no completion choice.")

        choice = choices[0]
        finish_reason = choice.get("finish_reason")
        message = choice.get("message")
        if finish_reason == "length":
            raise NvidiaAPIError(
                "NVIDIA completion reached the token limit before a complete final answer."
            )
        if not isinstance(message, dict):
            raise NvidiaAPIError("NVIDIA returned an invalid completion message.")
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            raise NvidiaAPIError(
                "NVIDIA returned no final answer content. Reasoning-only output is rejected."
            )
        return content
