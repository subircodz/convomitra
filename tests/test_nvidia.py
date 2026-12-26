import json
from unittest.mock import patch

import pytest

from convomitra.llm.nvidia import (
    DEFAULT_NVIDIA_MODEL,
    NvidiaAPIError,
    NvidiaNemotronTextGenerator,
)


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self.payload = json.dumps(payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.payload


def make_generator(**kwargs):
    return NvidiaNemotronTextGenerator(api_key="test-secret", **kwargs)


def test_nvidia_sends_json_mode_and_disables_thinking_by_default() -> None:
    response = {
        "choices": [{
            "message": {"role": "assistant", "content": '{"action":"no_response"}'},
            "finish_reason": "stop",
        }]
    }
    with patch("convomitra.llm.nvidia.urlopen", return_value=FakeResponse(response)) as mocked:
        generator = make_generator()
        result = generator.generate("Test prompt")

    request = mocked.call_args.args[0]
    payload = json.loads(request.data)
    assert result == '{"action":"no_response"}'
    assert request.full_url == (
        "https://integrate.api.nvidia.com/v1/chat/completions"
    )
    assert request.get_header("Authorization") == "Bearer test-secret"
    assert payload["model"] == DEFAULT_NVIDIA_MODEL
    assert DEFAULT_NVIDIA_MODEL == "nvidia/nemotron-3-ultra-550b-a55b"
    assert "response_format" not in payload
    assert payload["reasoning_effort"] == "none"
    assert payload["stream"] is False


def test_nvidia_rejects_reasoning_only_completion() -> None:
    response = {
        "choices": [{
            "message": {"role": "assistant", "content": None,
                        "reasoning_content": "private reasoning"},
            "finish_reason": "stop",
        }]
    }
    with patch("convomitra.llm.nvidia.urlopen", return_value=FakeResponse(response)):
        with pytest.raises(NvidiaAPIError, match="no final answer"):
            make_generator().generate("Test prompt")


def test_nvidia_rejects_length_truncated_completion() -> None:
    response = {
        "choices": [{
            "message": {"role": "assistant", "content": '{"action":'},
            "finish_reason": "length",
        }]
    }
    with patch("convomitra.llm.nvidia.urlopen", return_value=FakeResponse(response)):
        with pytest.raises(NvidiaAPIError, match="token limit"):
            make_generator().generate("Test prompt")


def test_nvidia_requires_api_key(monkeypatch) -> None:
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    with pytest.raises(ValueError, match="NVIDIA_API_KEY"):
        NvidiaNemotronTextGenerator()


def test_nvidia_rejects_empty_prompt() -> None:
    with pytest.raises(ValueError, match="prompt"):
        make_generator().generate("  ")
