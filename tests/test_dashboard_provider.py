import pytest

from convomitra import dashboard
from convomitra.llm.nvidia import NvidiaNemotronTextGenerator
from convomitra.llm.ollama import OllamaTextGenerator


def test_live_provider_defaults_to_ollama(monkeypatch) -> None:
    monkeypatch.delenv("CONVOMITRA_LLM_PROVIDER", raising=False)
    generator = dashboard.build_live_text_generator()
    assert isinstance(generator, OllamaTextGenerator)


def test_live_provider_can_select_nvidia(monkeypatch) -> None:
    monkeypatch.setenv("CONVOMITRA_LLM_PROVIDER", "nvidia")
    monkeypatch.setenv("NVIDIA_API_KEY", "test-only-key")
    generator = dashboard.build_live_text_generator()
    assert isinstance(generator, NvidiaNemotronTextGenerator)
    assert generator.model == "nvidia/nemotron-3-ultra-550b-a55b"


def test_live_provider_rejects_unknown_value(monkeypatch) -> None:
    monkeypatch.setenv("CONVOMITRA_LLM_PROVIDER", "unknown")
    with pytest.raises(ValueError, match="CONVOMITRA_LLM_PROVIDER"):
        dashboard.build_live_text_generator()
