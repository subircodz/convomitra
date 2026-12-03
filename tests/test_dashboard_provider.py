import pytest

from convomitra import dashboard
from convomitra.llm.nvidia import NvidiaNemotronTextGenerator
from convomitra.llm.ollama import OllamaTextGenerator


def test_live_provider_defaults_to_nvidia(monkeypatch) -> None:
    monkeypatch.delenv("CONVOMITRA_LLM_PROVIDER", raising=False)
    monkeypatch.setenv("NVIDIA_API_KEY", "test-only-key")
    generator = dashboard.build_live_text_generator()
    assert isinstance(generator, NvidiaNemotronTextGenerator)


def test_live_provider_fails_closed_without_nvidia_key(monkeypatch) -> None:
    monkeypatch.delenv("CONVOMITRA_LLM_PROVIDER", raising=False)
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    with pytest.raises(ValueError, match="NVIDIA_API_KEY"):
        dashboard.build_live_text_generator()


def test_live_provider_can_select_ollama(monkeypatch) -> None:
    monkeypatch.setenv("CONVOMITRA_LLM_PROVIDER", "ollama")
    monkeypatch.setenv("NVIDIA_API_KEY", "test-only-key")
    generator = dashboard.build_live_text_generator()
    assert isinstance(generator, OllamaTextGenerator)


def test_live_provider_rejects_unknown_value(monkeypatch) -> None:
    monkeypatch.setenv("CONVOMITRA_LLM_PROVIDER", "unknown")
    with pytest.raises(ValueError, match="CONVOMITRA_LLM_PROVIDER"):
        dashboard.build_live_text_generator()
