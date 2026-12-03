"""Optional Ollama adapter using Python's standard library only."""
from __future__ import annotations

import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class OllamaError(RuntimeError):
    """Raised when Ollama cannot return a usable completion."""


class OllamaTextGenerator:
    """Call a local Ollama /api/generate endpoint."""

    def __init__(
        self, *, model: str = "phi3:mini",
        base_url: str = "http://127.0.0.1:11434",
        timeout_seconds: float = 90.0,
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
        self.model = model.strip()
        self.endpoint = base_url.rstrip("/") + "/api/generate"
        self.timeout_seconds = float(timeout_seconds)

    def generate(self, prompt: str) -> str:
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("prompt must be a non-empty string.")
        payload = json.dumps({
            "model": self.model, "prompt": prompt, "stream": False, "format": "json"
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
