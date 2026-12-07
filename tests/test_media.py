import base64
import json
from unittest.mock import patch

import pytest

from convomitra.llm.media import MediaProcessingError, OptInCloudMediaProcessor


class FakeResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.payload


def make_processor(**kwargs):
    return OptInCloudMediaProcessor(
        cloud_enabled=True, api_key="test-secret", **kwargs
    )


def test_cloud_media_is_disabled_by_default(monkeypatch):
    monkeypatch.delenv("CONVOMITRA_CLOUD_MEDIA_ENABLED", raising=False)
    processor = OptInCloudMediaProcessor(api_key="test-secret")
    with pytest.raises(MediaProcessingError, match="disabled"):
        processor.describe_image(b"image", "image/jpeg")


def test_image_is_sent_as_base64_data_uri():
    response = {"choices": [{"message": {"content": "A cat on a sofa."}}]}
    with patch("convomitra.llm.media.urlopen", return_value=FakeResponse(response)) as mocked:
        result = make_processor().describe_image(b"fake-image-bytes", "image/jpeg")
    payload = json.loads(mocked.call_args.args[0].data)
    image_part = payload["messages"][0]["content"][1]
    assert result.description == "A cat on a sofa."
    assert image_part["type"] == "image_url"
    assert image_part["image_url"]["url"] == (
        "data:image/jpeg;base64," + base64.b64encode(b"fake-image-bytes").decode()
    )


def test_image_rejects_wrong_mime_type():
    with pytest.raises(MediaProcessingError, match="MIME"):
        make_processor().describe_image(b"data", "application/pdf")


def test_image_rejects_oversized_data():
    processor = make_processor(max_media_bytes=3)
    with pytest.raises(MediaProcessingError, match="size limit"):
        processor.describe_image(b"four", "image/png")


def test_audio_requires_separately_configured_transcription_service():
    processor = make_processor()
    with pytest.raises(MediaProcessingError, match="endpoint is not configured"):
        processor.transcribe_audio(b"audio", "audio/ogg")


def test_audio_transcription_posts_multipart_file():
    response = {"text": "কেনে আছা?"}
    with patch("convomitra.llm.media.urlopen", return_value=FakeResponse(response)) as mocked:
        processor = make_processor(
            transcription_base_url="https://speech.example/v1",
            transcription_model="nemotron-transcribe",
        )
        result = processor.transcribe_audio(b"voice-bytes", "audio/ogg", language="as")
    request = mocked.call_args.args[0]
    assert request.full_url == "https://speech.example/v1/audio/transcriptions"
    assert b'name="file"' in request.data
    assert b"voice-bytes" in request.data
    assert request.get_header("Authorization") is None
    assert result.transcript == "কেনে আছা?"


def test_cloud_enabled_requires_key(monkeypatch):
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    with pytest.raises(ValueError, match="NVIDIA_API_KEY"):
        OptInCloudMediaProcessor(cloud_enabled=True)



def test_transcription_endpoint_uses_its_own_optional_credential():
    response = {"text": "Hello"}
    with patch("convomitra.llm.media.urlopen", return_value=FakeResponse(response)) as mocked:
        processor = make_processor(
            transcription_base_url="https://speech.example/v1",
            transcription_api_key="speech-secret",
        )
        processor.transcribe_audio(b"voice-bytes", "audio/ogg")
    request = mocked.call_args.args[0]
    assert request.get_header("Authorization") == "Bearer speech-secret"


def test_pdf_text_is_extracted_locally_before_cloud_vision(monkeypatch):
    from subprocess import CompletedProcess

    def fake_run(args, **kwargs):
        assert args[0] == "pdftotext"
        return CompletedProcess(args, 0, stdout=b"Invoice total: 2500 INR", stderr=b"")

    monkeypatch.setattr("convomitra.llm.media.subprocess.run", fake_run)
    processor = make_processor()
    result = processor.describe_document(b"%PDF-fake", "application/pdf")
    assert result.media_kind == "document"
    assert result.description == "Invoice total: 2500 INR"


def test_provider_configuration_can_be_supplied_through_environment(monkeypatch):
    monkeypatch.setenv("CONVOMITRA_VISION_MODEL", "nvidia/test-vl")
    monkeypatch.setenv("CONVOMITRA_VISION_BASE_URL", "https://vision.example/v1")
    monkeypatch.setenv("CONVOMITRA_TRANSCRIPTION_BASE_URL", "https://speech.example/v1")
    monkeypatch.setenv("CONVOMITRA_TRANSCRIPTION_MODEL", "test-transcriber")
    processor = OptInCloudMediaProcessor(cloud_enabled=True, api_key="vision-key")
    assert processor.vision_model == "nvidia/test-vl"
    assert processor.vision_endpoint == "https://vision.example/v1/chat/completions"
    assert processor.transcription_endpoint == "https://speech.example/v1/audio/transcriptions"
    assert processor.transcription_model == "test-transcriber"
