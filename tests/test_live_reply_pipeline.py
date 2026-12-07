from __future__ import annotations

import json
from datetime import UTC, datetime

from convomitra.core.communication import ConversationMessage
from convomitra.core.contact_profiles import ContactProfileStore
from convomitra.core.contacts import ApprovedContactStore
from convomitra.core.conversation_history import ConversationHistoryStore
from convomitra.core.history_learning import StyleProfileReviewStore
from convomitra.dashboard import draft_live_inbound


class FakeGenerator:
    def generate(self, prompt: str) -> str:
        assert '"relationship": "close_friend"' in prompt
        assert '"tone": "playful"' in prompt
        assert '"language_preference": "romanised_bengali"' in prompt
        assert '"allow_humour": true' in prompt
        assert '"allow_teasing": true' in prompt
        assert '"allow_reactions": true' in prompt
        assert '"autonomy": "natural"' in prompt
        assert '"Arey kichu na re 😄"' in prompt
        assert '"Ki khobor?"' in prompt
        assert '"message_id": "earlier-owner-message"' in prompt
        assert '"text": "Arey kichu na re 😄"' in prompt
        return json.dumps({
            "action": "reply",
            "text": "Tumi bolo, ki khobor?",
            "reaction": None,
            "reason": "friendly_follow_up",
        })


def test_live_inbound_uses_approved_review_profile_and_contact_owner_style(
    tmp_path, monkeypatch
) -> None:
    import convomitra.dashboard as dashboard

    database = tmp_path / "app.sqlite3"
    monkeypatch.setattr(dashboard, "APP_DB", database)
    monkeypatch.setattr(
        dashboard,
        "connector_request",
        lambda path: [{
            "jid": "friend@s.whatsapp.net",
            "auto_reply_candidate": True,
            "auto_reply_enabled": True,
        }],
    )
    sync_arguments = {}
    monkeypatch.setattr(
        dashboard, "sync_selected_history", lambda **kwargs: sync_arguments.update(kwargs)
    )
    monkeypatch.setattr(
        dashboard, "build_live_text_generator", lambda: FakeGenerator()
    )

    contact_id = "friend@s.whatsapp.net"
    reviews = StyleProfileReviewStore(database)
    reviews.save_inferred(contact_id, {
        "language": "romanised_bengali",
        "sample_count": 12,
    })
    reviews.review(
        contact_id,
        status="approved",
        overrides={
            "relationship": "close_friend",
            "tone": "playful",
            "language": "romanised_bengali",
        },
    )
    ApprovedContactStore(database).approve(contact_id)
    ConversationHistoryStore(database).add_message(
        provider="whatsapp-linked-device",
        contact_id=contact_id,
        message=ConversationMessage(
            message_id="owner-style-1",
            sender_id="owner",
            text="Arey kichu na re 😄",
            sent_at=datetime.fromtimestamp(1796299100, tz=UTC),
            is_from_owner=True,
        ),
    )

    result = draft_live_inbound({
        "contactId": contact_id,
        "messageId": contact_id + ":live-1:0",
        "text": "Ki khobor?",
        "replyTo": {
            "messageId": "earlier-owner-message",
            "sender": "owner",
            "text": "Arey kichu na re 😄",
        },
        "timestamp": 1796299200,
    })

    assert result["status"] == "ready"
    assert result["action"] == "reply"
    assert result["text"] == "Tumi bolo, ki khobor?"
    assert result["sent"] is False
    assert result["autoReplyEnabled"] is True
    assert sync_arguments["before_timestamp"] == 1796299200
    saved_profile = ContactProfileStore(database).get(contact_id)
    assert saved_profile is not None
    assert saved_profile.relationship.value == "close_friend"
    assert saved_profile.tone.value == "playful"
    assert saved_profile.language.value == "romanised_bengali"
    assert saved_profile.allow_humour is True
    assert saved_profile.allow_teasing is True
    assert saved_profile.allow_reactions is True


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
