"""Optional Ollama adapter using Python's standard library only."""
from __future__ import annotations

import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class OllamaError(RuntimeError):
    """Raised when Ollama cannot return a usable completion."""


DRAFT_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "action": {
            "type": "string",
            "enum": ["reply", "react", "no_response", "human_review"],
        },
        "text": {"type": ["string", "null"]},
        "reaction": {"type": ["string", "null"]},
        "reason": {"type": "string"},
    },
    "required": ["action", "text", "reaction", "reason"],
    "additionalProperties": False,
}


class OllamaTextGenerator:
    """Call a local Ollama /api/generate endpoint with a bounded JSON response."""

    def __init__(
        self, *, model: str = "phi3:mini",
        base_url: str = "http://127.0.0.1:11434",
        timeout_seconds: float = 90.0,
        max_output_tokens: int = 160,
    ) -> None:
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
        if (
            isinstance(max_output_tokens, bool)
            or not isinstance(max_output_tokens, int)
            or not 1 <= max_output_tokens <= 1024
        ):
            raise ValueError("max_output_tokens must be an integer from 1 to 1024.")
        self.model = model.strip()
        self.endpoint = base_url.rstrip("/") + "/api/generate"
        self.timeout_seconds = float(timeout_seconds)
        self.max_output_tokens = max_output_tokens

    def generate(self, prompt: str) -> str:
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("prompt must be a non-empty string.")
        payload = json.dumps({
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "format": DRAFT_RESPONSE_SCHEMA,
            "options": {"num_predict": self.max_output_tokens},
        }).encode("utf-8")
        request = Request(
            self.endpoint, data=payload,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                result = json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
            raise OllamaError("Ollama request failed or returned invalid JSON.") from exc
        generated = result.get("response") if isinstance(result, dict) else None
        if not isinstance(generated, str) or not generated.strip():
            raise OllamaError("Ollama returned an empty or invalid completion.")
        return generated
