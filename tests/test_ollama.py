from __future__ import annotations

import json

import pytest

from convomitra.llm.ollama import DRAFT_RESPONSE_SCHEMA, OllamaError, OllamaTextGenerator


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self.body = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self) -> bytes:
        return self.body


def test_generator_sends_json_schema_and_limits_output(monkeypatch) -> None:
    captured: dict = {}

    def fake_urlopen(request, timeout):
        captured["request"] = request
        captured["timeout"] = timeout
        captured["body"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse({"response": json.dumps({
            "action": "no_response",
            "text": None,
            "reaction": None,
            "reason": "conversation_finished",
        })})

    monkeypatch.setattr("convomitra.llm.ollama.urlopen", fake_urlopen)
    generator = OllamaTextGenerator(timeout_seconds=300)
    result = generator.generate("Use the supplied conversation history.")

    assert json.loads(result)["action"] == "no_response"
    assert captured["timeout"] == 300
    assert captured["body"]["format"] == DRAFT_RESPONSE_SCHEMA
    assert captured["body"]["options"]["num_predict"] == 160
    assert captured["body"]["stream"] is False


def test_generator_rejects_invalid_output_token_limit() -> None:
    with pytest.raises(ValueError):
        OllamaTextGenerator(max_output_tokens=0)
    with pytest.raises(ValueError):
        OllamaTextGenerator(max_output_tokens=1025)


def test_generator_rejects_empty_completion(monkeypatch) -> None:
    monkeypatch.setattr(
        "convomitra.llm.ollama.urlopen",
        lambda *args, **kwargs: FakeResponse({"response": " "}),
    )
    with pytest.raises(OllamaError, match="empty or invalid completion"):
        OllamaTextGenerator().generate("Return a valid draft.")
