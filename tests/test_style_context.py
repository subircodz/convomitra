from datetime import UTC, datetime

from convomitra.core.communication import ContactCommunicationProfile, ConversationMessage
from convomitra.core.style_context import build_contact_style_evidence


def message(message_id: str, sender: str, text: str, owner: bool) -> ConversationMessage:
    return ConversationMessage(
        message_id=message_id,
        sender_id=sender,
        text=text,
        sent_at=datetime(2026, 12, 3, tzinfo=UTC),
        is_from_owner=owner,
    )


def test_style_evidence_uses_only_owner_messages_from_supplied_contact_history() -> None:
    history = (
        message("1", "friend-1", "ki korchis?", False),
        message("2", "owner", "arey kichu na re 😄", True),
        message("3", "owner", "na re, ekhono ber hoi ni", True),
        message("4", "friend-1", "office a niki?", False),
    )

    evidence = build_contact_style_evidence(history)

    assert evidence["evidence_level"] == "contact_history"
    assert evidence["owner_message_examples"] == [
        "arey kichu na re 😄",
        "na re, ekhono ber hoi ni",
    ]
    assert "ki korchis?" not in str(evidence)
    assert "office a niki?" not in str(evidence)


def test_style_evidence_excludes_sensitive_examples() -> None:
    history = (
        message("1", "owner", "My OTP is 123456", True),
        message("2", "owner", "Arey ki khobor re 😄", True),
    )

    evidence = build_contact_style_evidence(history)

    assert evidence["owner_message_examples"] == ["Arey ki khobor re 😄"]


def test_style_evidence_without_owner_messages_is_explicitly_empty() -> None:
    history = (message("1", "friend-1", "hello", False),)

    evidence = build_contact_style_evidence(history)

    assert evidence["evidence_level"] == "none"
    assert evidence["owner_message_examples"] == []


def test_prompt_context_can_include_only_this_contact_owner_style_examples() -> None:
    from convomitra.core.communication import (
        ContactCommunicationProfile,
        build_conversation_context,
    )
    from convomitra.core.conversation_engine import build_prompt

    history = (
        message("1", "friend-1", "ki korchis?", False),
        message("2", "owner", "arey kichu na re 😄", True),
        message("3", "friend-1", "office a niki?", False),
    )
    context = build_conversation_context(
        contact_id="friend-1",
        history=history,
        profile=ContactCommunicationProfile(contact_id="friend-1"),
    )

    prompt = build_prompt(context)

    assert '"owner_message_examples": ["arey kichu na re 😄"]' in prompt
    assert '"evidence_level": "contact_history"' in prompt


def test_prompt_infers_relationship_and_tone_when_no_profile_is_configured() -> None:
    from convomitra.core.communication import build_conversation_context
    from convomitra.core.conversation_engine import build_prompt

    history = (
        message("1", "friend-1", "ki korchis?", False),
        message("2", "owner", "arey kichu na re 😄", True),
        message("3", "owner", "na re, ekhono ber hoi ni", True),
        message("4", "friend-1", "office a niki?", False),
    )
    context = build_conversation_context(
        contact_id="friend-1",
        history=history,
        profile=ContactCommunicationProfile(contact_id="friend-1"),
    )

    prompt = build_prompt(context, profile_configured=False)

    assert '"profile_configured": false' in prompt
    assert '"relationship": "infer_from_same_contact_history"' in prompt
    assert '"tone": "infer_from_owner_style_examples"' in prompt
    assert "If no profile exists, infer the relationship and tone" in prompt


def test_style_evidence_excludes_links_and_media_placeholders() -> None:
    history = (
        message("1", "owner", "https://example.com/my-profile", True),
        message("2", "owner", "<Media omitted>", True),
        message("3", "owner", "Nice to see you again 😄", True),
    )

    evidence = build_contact_style_evidence(history)

    assert evidence["owner_message_examples"] == ["Nice to see you again 😄"]
