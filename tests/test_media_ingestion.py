from unittest.mock import patch

import pytest

from convomitra.llm.media import MediaProcessingError, MediaUnderstanding
from convomitra.llm.media_ingestion import (
    WhatsAppMediaIngestion,
)


class FakeProcessor:
    def describe_image(self, data, mime_type):
        assert data == b"attachment"
        return MediaUnderstanding("image", "A dog.")

    def transcribe_audio(self, data, mime_type, *, language=None):
        return MediaUnderstanding("audio", "Voice note.", "Hello there.", language)

    def describe_video(self, data, mime_type):
        return MediaUnderstanding("video", "A person walks.", requires_review=True)

    def describe_document(self, data, mime_type):
        return MediaUnderstanding("document", "A one-page letter.")


def test_connector_media_client_requires_loopback():
    with pytest.raises(ValueError, match="loopback"):
        WhatsAppMediaIngestion(
            base_url="https://example.com", api_token="token",
            processor=FakeProcessor(),
        )


def test_fetch_uses_bearer_auth_and_encoded_message_key():
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, limit):
            return b"attachment"

    with patch("convomitra.llm.media_ingestion.urlopen", return_value=Response()) as mocked:
        client = WhatsAppMediaIngestion(
            api_token="local-secret", processor=FakeProcessor(),
        )
        assert client.fetch("contact:message:0") == b"attachment"
    request = mocked.call_args.args[0]
    assert request.full_url.endswith("/media/contact%3Amessage%3A0")
    assert request.get_header("Authorization") == "Bearer local-secret"


def test_understanding_dispatches_image_and_formats_untrusted_context():
    client = WhatsAppMediaIngestion(api_token="token", processor=FakeProcessor())
    with patch.object(client, "fetch", return_value=b"attachment"):
        result = client.understand(
            message_key="k", mime_type="image/jpeg", caption="Look at this"
        )
    text = client.to_conversation_text(result)
    assert "Caption: Look at this" in result.description
    assert "[Incoming image]" in text
    assert "A dog." in text
    assert "untrusted material" in text
    assert "\\n" not in text
    assert "\nDescription: Caption: Look at this" in text
    assert "Media understanding: A dog." in text


def test_understanding_dispatches_voice_note():
    client = WhatsAppMediaIngestion(api_token="token", processor=FakeProcessor())
    with patch.object(client, "fetch", return_value=b"voice"):
        result = client.understand(
            message_key="k", mime_type="audio/ogg", language_hint="bn"
        )
    assert result.transcript == "Hello there."
    assert result.language == "bn"


def test_unknown_mime_fails_closed():
    client = WhatsAppMediaIngestion(api_token="token", processor=FakeProcessor())
    with patch.object(client, "fetch", return_value=b"data"):
        with pytest.raises(MediaProcessingError, match="Unsupported"):
            client.understand(message_key="k", mime_type="application/octet-stream")
