from __future__ import annotations

import json

from convomitra.core.contact_profiles import ContactProfileStore
from convomitra.core.contacts import ApprovedContactStore
from convomitra.core.history_learning import StyleProfileReviewStore
from convomitra.dashboard import draft_live_inbound


class FakeGenerator:
    def generate(self, prompt: str) -> str:
        assert '"relationship": "close_friend"' in prompt
        assert '"tone": "playful"' in prompt
        assert '"Ki khobor?"' in prompt
        return json.dumps({
            "action": "reply",
            "text": "Tumi bolo, ki khobor?",
            "reaction": None,
            "reason": "friendly_follow_up",
        })


def test_live_inbound_uses_approved_review_profile_and_whatsapp_history(
    tmp_path, monkeypatch
) -> None:
    import convomitra.dashboard as dashboard

    database = tmp_path / "app.sqlite3"
    monkeypatch.setattr(dashboard, "APP_DB", database)
    monkeypatch.setattr(
        dashboard,
        "connector_request",
        lambda path: [{"jid": "friend@s.whatsapp.net", "auto_reply_candidate": True}],
    )
    monkeypatch.setattr(dashboard, "sync_selected_history", lambda **kwargs: None)
    monkeypatch.setattr(
        dashboard,
        "OllamaTextGenerator",
        lambda **kwargs: FakeGenerator(),
    )

    reviews = StyleProfileReviewStore(database)
    reviews.save_inferred("friend@s.whatsapp.net", {
        "language": "romanised_bengali",
        "sample_count": 12,
    })
    reviews.review(
        "friend@s.whatsapp.net",
        status="approved",
        overrides={"relationship": "close_friend", "tone": "playful"},
    )
    ApprovedContactStore(database).approve("friend@s.whatsapp.net")

    result = draft_live_inbound({
        "contactId": "friend@s.whatsapp.net",
        "messageId": "friend@s.whatsapp.net:live-1:0",
        "text": "Ki khobor?",
        "timestamp": 1796299200,
    })

    assert result["status"] == "ready"
    assert result["action"] == "reply"
    assert result["text"] == "Tumi bolo, ki khobor?"
    assert result["sent"] is False
    saved_profile = ContactProfileStore(database).get("friend@s.whatsapp.net")
    assert saved_profile is not None
    assert saved_profile.relationship.value == "close_friend"
    assert saved_profile.tone.value == "playful"


def test_live_inbound_skips_unapproved_contact(tmp_path, monkeypatch) -> None:
    import convomitra.dashboard as dashboard

    database = tmp_path / "app.sqlite3"
    monkeypatch.setattr(dashboard, "APP_DB", database)
    monkeypatch.setattr(
        dashboard,
        "connector_request",
        lambda path: [{"jid": "pending@s.whatsapp.net", "auto_reply_candidate": True}],
    )
    result = draft_live_inbound({
        "contactId": "pending@s.whatsapp.net",
        "messageId": "pending@s.whatsapp.net:live-2:0",
        "text": "Hello",
        "timestamp": 1796299200,
    })
    assert result == {"status": "skipped", "reason": "contact_not_approved"}


def test_live_inbound_never_processes_group_messages() -> None:
    try:
        draft_live_inbound({
            "contactId": "group@g.us",
            "messageId": "group@g.us:live-3:0",
            "text": "Hello",
            "timestamp": 1796299200,
        })
    except ValueError as exc:
        assert "Group and broadcast" in str(exc)
    else:
        raise AssertionError("Group messages must be rejected.")
