from datetime import UTC, datetime, timedelta

import pytest

from convomitra.core.communication import (
    AutonomyMode,
    CommunicationTone,
    ContactCommunicationProfile,
    ConversationContext,
    ConversationMessage,
    LanguagePreference,
    Relationship,
    build_conversation_context,
)


def test_relationship_defaults_are_not_one_size_fits_all() -> None:
    elder = ContactCommunicationProfile.for_relationship("elder-1", Relationship.ELDER)
    manager = ContactCommunicationProfile.for_relationship("manager-1", Relationship.MANAGER)
    friend = ContactCommunicationProfile.for_relationship("friend-1", Relationship.CLOSE_FRIEND)

    assert elder.tone is CommunicationTone.RESPECTFUL
    assert not elder.allow_humour and not elder.allow_teasing
    assert manager.tone is CommunicationTone.PROFESSIONAL
    assert not manager.allow_humour and not manager.allow_teasing
    assert friend.tone is CommunicationTone.PLAYFUL
    assert friend.allow_humour and friend.allow_teasing


def test_partner_profile_defaults_are_warm_without_assuming_teasing() -> None:
    partner = ContactCommunicationProfile.for_relationship("partner-1", Relationship.PARTNER)
    assert partner.tone is CommunicationTone.FRIENDLY
    assert partner.allow_humour
    assert not partner.allow_teasing
    assert partner.allow_reactions


def test_relationship_defaults_use_selected_natural_autonomy() -> None:
    profile = ContactCommunicationProfile.for_relationship("friend-1", Relationship.FRIEND)
    assert profile.autonomy is AutonomyMode.NATURAL


def test_unknown_relationship_defaults_are_conservative() -> None:
    profile = ContactCommunicationProfile(contact_id="unknown-1")
    assert profile.relationship is Relationship.OTHER
    assert profile.tone is CommunicationTone.RESPECTFUL
    assert profile.autonomy is AutonomyMode.CONSERVATIVE
    assert not profile.allow_humour
    assert not profile.allow_teasing


def test_assamese_and_romanised_assamese_are_distinct_preferences() -> None:
    assamese = ContactCommunicationProfile(
        contact_id="a", language=LanguagePreference.ASSAMESE
    )
    romanised = ContactCommunicationProfile(
        contact_id="b", language=LanguagePreference.ROMANISED_ASSAMESE
    )
    assert assamese.language is LanguagePreference.ASSAMESE
    assert romanised.language is LanguagePreference.ROMANISED_ASSAMESE


def test_teasing_requires_humour_permission() -> None:
    with pytest.raises(ValueError, match="requires allow_humour"):
        ContactCommunicationProfile(contact_id="x", allow_teasing=True)


def test_special_instructions_are_bounded() -> None:
    with pytest.raises(ValueError, match="1000 characters"):
        ContactCommunicationProfile(contact_id="x", special_instructions="x" * 1001)


def make_message(
    message_id: str,
    sender_id: str,
    text: str,
    minutes: int,
    *,
    is_from_owner: bool,
) -> ConversationMessage:
    return ConversationMessage(
        message_id=message_id,
        sender_id=sender_id,
        text=text,
        sent_at=datetime(2026, 12, 3, 5, tzinfo=UTC) + timedelta(minutes=minutes),
        is_from_owner=is_from_owner,
    )


def sample_history() -> tuple[ConversationMessage, ...]:
    return (
        make_message("1", "contact-1", "Good morning", 0, is_from_owner=False),
        make_message("2", "owner", "Good morning", 1, is_from_owner=True),
        make_message("3", "contact-1", "Are you available?", 2, is_from_owner=False),
    )


def test_context_contains_history_and_ends_with_latest_inbound() -> None:
    profile = ContactCommunicationProfile.for_relationship("contact-1", Relationship.MANAGER)
    context = build_conversation_context(
        contact_id="contact-1", history=sample_history(), profile=profile
    )
    assert len(context.messages) == 3
    assert context.messages[-1].text == "Are you available?"
    assert context.profile.tone is CommunicationTone.PROFESSIONAL


def test_context_is_bounded_without_dropping_latest_inbound() -> None:
    history = sample_history()
    context = build_conversation_context(
        contact_id="contact-1",
        history=history,
        profile=ContactCommunicationProfile(contact_id="contact-1"),
        max_messages=2,
    )
    assert [message.message_id for message in context.messages] == ["2", "3"]


def test_context_rejects_history_that_does_not_end_with_inbound() -> None:
    history = sample_history()[:2]
    with pytest.raises(ValueError, match="end with an inbound"):
        ConversationContext(
            contact_id="contact-1",
            messages=history,
            profile=ContactCommunicationProfile(contact_id="contact-1"),
        )


def test_context_rejects_out_of_order_history() -> None:
    history = sample_history()
    with pytest.raises(ValueError, match="chronological"):
        build_conversation_context(
            contact_id="contact-1",
            history=(history[1], history[0], history[2]),
            profile=ContactCommunicationProfile(contact_id="contact-1"),
        )


def test_context_rejects_message_from_another_contact() -> None:
    history = (
        make_message("1", "someone-else", "Hello", 0, is_from_owner=False),
        make_message("2", "contact-1", "Hi", 1, is_from_owner=False),
    )
    with pytest.raises(ValueError, match="belong to the conversation contact"):
        build_conversation_context(
            contact_id="contact-1",
            history=history,
            profile=ContactCommunicationProfile(contact_id="contact-1"),
        )


def test_context_rejects_profile_for_another_contact() -> None:
    with pytest.raises(ValueError, match="must match"):
        ConversationContext(
            contact_id="contact-1",
            messages=sample_history(),
            profile=ContactCommunicationProfile(contact_id="contact-2"),
        )


def test_context_requires_timezone_aware_message_timestamps() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        ConversationMessage(
            message_id="1",
            sender_id="contact-1",
            text="Hi",
            sent_at=datetime(2026, 12, 3),
            is_from_owner=False,
        )


def test_context_limit_must_be_positive() -> None:
    with pytest.raises(ValueError, match="positive integer"):
        build_conversation_context(
            contact_id="contact-1",
            history=sample_history(),
            profile=ContactCommunicationProfile(contact_id="contact-1"),
            max_messages=0,
        )
