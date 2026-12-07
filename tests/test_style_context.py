from datetime import UTC, datetime

from convomitra.core.communication import ContactCommunicationProfile, ConversationMessage
from convomitra.core.style_context import (
    build_contact_language_style_evidence,
    build_contact_style_evidence,
)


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


def test_prompt_keeps_relationship_unconfigured_without_owner_review() -> None:
    from convomitra.core.communication import build_conversation_context
    from convomitra.core.conversation_engine import build_prompt

    history = (
        message("1", "friend-1", "ki korchis?", False),
        message("2", "owner", "arey kichu na re 😄", True),
        message("3", "owner", "na re, ekhono ber hoi ni", True),
        message("4", "friend-1", "office a niki?", False),
        message("5", "friend-1", "achha thik ase", False),
    )
    context = build_conversation_context(
        contact_id="friend-1",
        history=history,
        profile=ContactCommunicationProfile(contact_id="friend-1"),
    )

    prompt = build_prompt(context, profile_configured=False)

    assert '"profile_configured": false' in prompt
    assert '"relationship": "unconfigured"' in prompt
    assert '"tone": "infer_from_owner_style_examples"' in prompt
    assert "Relationship may be used only when the owner explicitly configures it" in prompt


def test_style_evidence_excludes_links_and_media_placeholders() -> None:
    history = (
        message("1", "owner", "https://example.com/my-profile", True),
        message("2", "owner", "<Media omitted>", True),
        message("3", "owner", "Nice to see you again 😄", True),
    )

    evidence = build_contact_style_evidence(history)

    assert evidence["owner_message_examples"] == ["Nice to see you again 😄"]



def test_contact_language_evidence_detects_tui_register_from_contact_only() -> None:
    history = (
        message("1", "friend-1", "Tui ki koris? Tor bari jabi?", False),
        message("2", "owner", "Ami ekhanei achi.", True),
    )

    evidence = build_contact_language_style_evidence(history)

    assert evidence["register_signal"] == "tui_informal"
    assert evidence["contact_message_examples"] == ["Tui ki koris? Tor bari jabi?"]
    assert "Ami ekhanei achi." not in str(evidence)


def test_contact_language_evidence_detects_tumi_register() -> None:
    history = (
        message("1", "friend-1", "Tumi ki koro? Tomar bari kothay?", False),
    )

    evidence = build_contact_language_style_evidence(history)

    assert evidence["register_signal"] == "tumi"


def test_contact_language_evidence_preserves_regional_colloquial_examples() -> None:
    history = (
        message(
            "1", "friend-1",
            "Aaske tumader ghorer shaamne aaisilam.", False,
        ),
    )

    evidence = build_contact_language_style_evidence(history)

    assert evidence["register_signal"] == "tumi"
    assert evidence["regional_colloquial_markers"] == ["aaisilam"]
    assert evidence["contact_message_examples"] == [
        "Aaske tumader ghorer shaamne aaisilam."
    ]


def test_prompt_includes_contact_language_register_evidence() -> None:
    from convomitra.core.communication import build_conversation_context
    from convomitra.core.conversation_engine import build_prompt

    history = (
        message("1", "friend-1", "Aaske tumader ghorer shaamne aaisilam.", False),
    )
    context = build_conversation_context(
        contact_id="friend-1",
        history=history,
        profile=ContactCommunicationProfile(contact_id="friend-1"),
    )

    prompt = build_prompt(context)

    assert '"contact_language_style_evidence"' in prompt
    assert '"aaisilam"' in prompt
    assert "Do not convert colloquial or regional Bengali into formal or textbook Bengali." in prompt
