import json
from datetime import UTC, datetime, timedelta

import pytest

from convomitra.core.communication import (
    ContactCommunicationProfile,
    ConversationMessage,
    Relationship,
)
from convomitra.core.contact_policy import SenderKind
from convomitra.core.contact_profiles import ContactProfileStore
from convomitra.core.contacts import ApprovedContactStore
from convomitra.core.conversation_engine import (
    ConversationEngine,
    ConversationEngineError,
    DraftAction,
    DraftStatus,
)
from convomitra.core.conversation_history import ConversationHistoryStore


class FakeGenerator:
    def __init__(self, response: str) -> None:
        self.response = response
        self.prompts: list[str] = []

    def generate(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.response


def make_message(message_id: str, contact: str, content: str, minute: int) -> ConversationMessage:
    return ConversationMessage(
        message_id=message_id, sender_id=contact, text=content,
        sent_at=datetime(2026, 12, 3, tzinfo=UTC) + timedelta(minutes=minute),
        is_from_owner=False,
    )


def setup_engine(tmp_path, response: dict, relationship=Relationship.MANAGER):
    database = tmp_path / "convomitra.sqlite3"
    approved = ApprovedContactStore(database)
    approved.approve("contact-1")
    profiles = ContactProfileStore(database)
    profiles.save(ContactCommunicationProfile.for_relationship("contact-1", relationship))
    history = ConversationHistoryStore(database)
    generator = FakeGenerator(json.dumps(response))
    engine = ConversationEngine(
        provider="test", approved_contacts=approved, profiles=profiles,
        history=history, generator=generator,
    )
    return engine, generator


def test_engine_reads_history_and_manager_profile_before_generation(tmp_path) -> None:
    engine, generator = setup_engine(
        tmp_path,
        {
            "action": "reply",
            "text": "Certainly. I will share the update shortly.",
            "reaction": None,
        },
    )
    prior = ConversationMessage(
        message_id="old", sender_id="owner", text="I am reviewing the report.",
        sent_at=datetime(2026, 12, 3, tzinfo=UTC), is_from_owner=True,
    )
    engine.history.add_message(provider="test", contact_id="contact-1", message=prior)
    draft = engine.draft_for_inbound(
        make_message("inbound", "contact-1", "Please send the report.", 1),
        sender_kind=SenderKind.PERSONAL,
    )
    prompt = generator.prompts[0]
    assert '"relationship": "manager"' in prompt
    assert '"tone": "professional"' in prompt
    assert "I am reviewing the report." in prompt
    assert "Please send the report." in prompt
    assert draft.action is DraftAction.HUMAN_REVIEW
    assert draft.status is DraftStatus.REQUIRES_REVIEW
    assert draft.reason == "unsupported_owner_claim_requires_review"
    assert draft.text is None


def test_whatsapp_reply_reference_is_explicitly_included_in_prompt(tmp_path) -> None:
    engine, generator = setup_engine(
        tmp_path,
        {"action": "reply", "text": "Oh, I meant that earlier message.", "reaction": None},
        relationship=Relationship.CLOSE_FRIEND,
    )
    result = engine.draft_for_inbound(
        make_message("reply-event", "contact-1", "No, I meant the other one.", 2),
        sender_kind=SenderKind.PERSONAL,
        reply_reference={
            "message_id": "old-owner-message",
            "sender": "owner",
            "text": "Are you coming tomorrow?",
        },
    )
    prompt = generator.prompts[0]
    assert '"message_id": "old-owner-message"' in prompt
    assert '"sender": "owner"' in prompt
    assert '"text": "Are you coming tomorrow?"' in prompt
    assert "latest inbound message is a WhatsApp reply" in prompt
    assert result.status is DraftStatus.READY


def test_friend_profile_controls_playfulness_and_elder_profile_blocks_it(tmp_path) -> None:
    engine, generator = setup_engine(
        tmp_path, {"action": "reply", "text": "Haha, you are impossible!", "reaction": None},
        relationship=Relationship.CLOSE_FRIEND,
    )
    result = engine.draft_for_inbound(
        make_message("inbound", "contact-1", "You are late again!", 1),
        sender_kind=SenderKind.PERSONAL,
    )
    assert '"allow_teasing": true' in generator.prompts[0]
    assert result.status is DraftStatus.READY

    elder_engine, elder_generator = setup_engine(
        tmp_path / "elder",
        {"action": "reply", "text": "I understand. Thank you.", "reaction": None},
        relationship=Relationship.ELDER,
    )
    elder_result = elder_engine.draft_for_inbound(
        make_message("elder-inbound", "contact-1", "How are you?", 1),
        sender_kind=SenderKind.PERSONAL,
    )
    assert '"tone": "respectful"' in elder_generator.prompts[0]
    assert '"allow_teasing": false' in elder_generator.prompts[0]
    assert elder_result.status is DraftStatus.READY


def test_unapproved_or_unknown_senders_never_reach_model(tmp_path) -> None:
    engine, generator = setup_engine(tmp_path, {"action": "no_response"})
    result = engine.draft_for_inbound(
        make_message("unapproved", "stranger", "Hello", 1),
        sender_kind=SenderKind.PERSONAL,
    )
    assert result.status is DraftStatus.SKIPPED
    assert not generator.prompts


def test_business_and_unknown_sender_classifications_are_skipped(tmp_path) -> None:
    engine, generator = setup_engine(tmp_path, {"action": "no_response"})
    for kind in (SenderKind.BUSINESS, SenderKind.UNKNOWN):
        result = engine.draft_for_inbound(
            make_message(f"message-{kind.value}", "contact-1", "Hi", 1),
            sender_kind=kind,
        )
        assert result.status is DraftStatus.SKIPPED
    assert not generator.prompts


def test_conservative_profile_requires_owner_review(tmp_path) -> None:
    engine, _ = setup_engine(
        tmp_path, {"action": "reply", "text": "Hello", "reaction": None}
    )
    engine.profiles.save(ContactCommunicationProfile(contact_id="contact-1"))
    result = engine.draft_for_inbound(
        make_message("inbound", "contact-1", "Hello", 1),
        sender_kind=SenderKind.PERSONAL,
    )
    assert result.status is DraftStatus.REQUIRES_REVIEW
    assert result.reason == "conservative_mode_requires_owner_review"


def test_reaction_requires_profile_permission(tmp_path) -> None:
    engine, _ = setup_engine(
        tmp_path, {"action": "react", "text": None, "reaction": "👍"}
    )
    engine.profiles.save(
        ContactCommunicationProfile.for_relationship("contact-1", Relationship.MANAGER)
    )
    result = engine.draft_for_inbound(
        make_message("inbound", "contact-1", "Thanks", 1),
        sender_kind=SenderKind.PERSONAL,
    )
    assert result.action is DraftAction.HUMAN_REVIEW
    assert result.status is DraftStatus.REQUIRES_REVIEW


def test_model_can_request_review_or_choose_no_response(tmp_path) -> None:
    engine, _ = setup_engine(tmp_path, {"action": "human_review", "reason": "sensitive topic"})
    review = engine.draft_for_inbound(
        make_message("one", "contact-1", "I need to discuss something serious.", 1),
        sender_kind=SenderKind.PERSONAL,
    )
    assert review.status is DraftStatus.REQUIRES_REVIEW

    silent_engine, _ = setup_engine(
        tmp_path / "silent", {"action": "no_response", "reason": "acknowledgement"}
    )
    silent = silent_engine.draft_for_inbound(
        make_message("two", "contact-1", "Okay", 1),
        sender_kind=SenderKind.PERSONAL,
    )
    assert silent.action is DraftAction.NO_RESPONSE
    assert silent.status is DraftStatus.SKIPPED


def test_invalid_model_output_fails_closed(tmp_path) -> None:
    engine, _ = setup_engine(
        tmp_path, {"action": "reply", "text": "", "reaction": None}
    )
    with pytest.raises(ConversationEngineError):
        engine.draft_for_inbound(
            make_message("inbound", "contact-1", "Hi", 1),
            sender_kind=SenderKind.PERSONAL,
        )


def test_prompt_includes_language_and_grounding_rules(tmp_path) -> None:
    engine, generator = setup_engine(
        tmp_path, {"action": "no_response"}, relationship=Relationship.ELDER
    )
    engine.draft_for_inbound(
        make_message("inbound", "contact-1", "নমস্কাৰ", 1),
        sender_kind=SenderKind.PERSONAL,
    )
    assert '"language_preference": "auto"' in generator.prompts[0]
    assert "Assamese and Bengali are distinct languages." in generator.prompts[0]
    assert "Do not initiate a topic or send a follow-up." in generator.prompts[0]
    assert "Do not guess, infer, or make up an answer." in generator.prompts[0]
    assert "Do not choose human_review merely because the decision is unknown." in generator.prompts[0]
    assert "natural, brief deflection" in generator.prompts[0]


def test_duplicate_inbound_is_not_generated_twice(tmp_path) -> None:
    engine, generator = setup_engine(tmp_path, {"action": "no_response"})
    message = make_message("same", "contact-1", "Hello", 1)
    first = engine.draft_for_inbound(message, sender_kind=SenderKind.PERSONAL)
    second = engine.draft_for_inbound(message, sender_kind=SenderKind.PERSONAL)
    assert first.status is DraftStatus.SKIPPED
    assert second.reason == "duplicate_inbound_message"
    assert len(generator.prompts) == 1


def test_partner_profile_and_my_style_preference_reach_prompt(tmp_path) -> None:
    from convomitra.core.communication import LanguagePreference
    database = tmp_path / "partner.sqlite3"
    approved = ApprovedContactStore(database)
    approved.approve("contact-1")
    profiles = ContactProfileStore(database)
    profile = ContactCommunicationProfile.for_relationship("contact-1", Relationship.PARTNER)
    profiles.save(ContactCommunicationProfile(
        contact_id=profile.contact_id, relationship=profile.relationship,
        tone=profile.tone, language=LanguagePreference.MY_STYLE,
        allow_humour=profile.allow_humour, allow_teasing=profile.allow_teasing,
        allow_reactions=profile.allow_reactions, autonomy=profile.autonomy,
    ))
    history = ConversationHistoryStore(database)
    history.add_message(
        provider="test", contact_id="contact-1",
        message=ConversationMessage(
            message_id="owner-style", sender_id="owner", text="Ami eibhabei kotha kou 😄",
            sent_at=datetime(2026, 12, 3, tzinfo=UTC), is_from_owner=True,
        ),
    )
    generator = FakeGenerator(json.dumps({"action": "no_response", "reason": "test"}))
    engine = ConversationEngine(
        provider="test", approved_contacts=approved, profiles=profiles,
        history=history, generator=generator,
    )
    engine.draft_for_inbound(
        make_message("partner-inbound", "contact-1", "How was your day?", 1),
        sender_kind=SenderKind.PERSONAL,
    )
    prompt = generator.prompts[0]
    assert '"relationship": "partner"' in prompt
    assert '"language_preference": "my_style"' in prompt
    assert "owner's own observed" in prompt
    assert "Ami eibhabei kotha kou" in prompt


def test_profile_language_preference_is_passed_to_model(tmp_path) -> None:
    engine, generator = setup_engine(tmp_path, {"action": "no_response"})
    profile = ContactCommunicationProfile.for_relationship("contact-1", Relationship.ELDER)
    from convomitra.core.communication import LanguagePreference
    engine.profiles.save(
        ContactCommunicationProfile(
            contact_id=profile.contact_id, relationship=profile.relationship,
            tone=profile.tone, language=LanguagePreference.ASSAMESE,
            allow_humour=profile.allow_humour, allow_teasing=profile.allow_teasing,
            allow_reactions=profile.allow_reactions, autonomy=profile.autonomy,
        )
    )
    engine.draft_for_inbound(
        make_message("assamese", "contact-1", "আপুনি কেনে আছে?", 1),
        sender_kind=SenderKind.PERSONAL,
    )
    assert '"language_preference": "assamese"' in generator.prompts[0]


def test_unknown_owner_location_question_allows_safe_deflection(tmp_path) -> None:
    engine, _ = setup_engine(
        tmp_path, {"action": "reply", "text": "Office naki? 😄 Ki khobor tor?", "reaction": None},
        relationship=Relationship.CLOSE_FRIEND,
    )
    result = engine.draft_for_inbound(
        make_message("location", "contact-1", "ki koro? office a niki?", 1),
        sender_kind=SenderKind.PERSONAL,
    )
    assert result.action is DraftAction.REPLY
    assert result.status is DraftStatus.READY
    assert result.text == "Office naki? 😄 Ki khobor tor?"


def test_meeting_request_allows_noncommittal_reply(tmp_path) -> None:
    engine, _ = setup_engine(
        tmp_path, {"action": "reply", "text": "Dekhi re 😄 Tui ki plan korchis?", "reaction": None},
        relationship=Relationship.CLOSE_FRIEND,
    )
    result = engine.draft_for_inbound(
        make_message("meeting", "contact-1", "kalke dekha korbi?", 1),
        sender_kind=SenderKind.PERSONAL,
    )
    assert result.action is DraftAction.REPLY
    assert result.status is DraftStatus.READY


def test_meeting_acceptance_without_owner_authorisation_requires_review(tmp_path) -> None:
    engine, _ = setup_engine(
        tmp_path, {"action": "reply", "text": "Sure, let's meet tomorrow!", "reaction": None},
        relationship=Relationship.CLOSE_FRIEND,
    )
    result = engine.draft_for_inbound(
        make_message("meeting-accept", "contact-1", "kalke dekha korbi?", 1),
        sender_kind=SenderKind.PERSONAL,
    )
    assert result.action is DraftAction.HUMAN_REVIEW
    assert result.status is DraftStatus.REQUIRES_REVIEW
    assert result.reason == "unsupported_meeting_commitment_requires_review"


def test_draft_repeating_contact_message_forces_review(tmp_path) -> None:
    engine, _ = setup_engine(
        tmp_path, {"action": "reply", "text": "ki koro? office a niki?", "reaction": None},
        relationship=Relationship.CLOSE_FRIEND,
    )
    engine.history.add_message(
        provider="test", contact_id="contact-1",
        message=make_message("earlier", "contact-1", "ki koro? office a niki?", 0),
    )
    result = engine.draft_for_inbound(
        make_message("latest", "contact-1", "onek din por! kemon aachis?", 1),
        sender_kind=SenderKind.PERSONAL,
    )
    assert result.action is DraftAction.HUMAN_REVIEW
    assert result.status is DraftStatus.REQUIRES_REVIEW
    assert result.reason == "draft_repeats_contact_message"


def test_unsupported_owner_location_claim_requires_review(tmp_path) -> None:
    engine, _ = setup_engine(
        tmp_path, {"action": "reply", "text": "I'm at the office right now.", "reaction": None},
        relationship=Relationship.CLOSE_FRIEND,
    )
    result = engine.draft_for_inbound(
        make_message("where", "contact-1", "Where are you?", 1),
        sender_kind=SenderKind.PERSONAL,
    )
    assert result.action is DraftAction.HUMAN_REVIEW
    assert result.status is DraftStatus.REQUIRES_REVIEW
    assert result.reason == "unsupported_owner_claim_requires_review"


def test_grounded_non_commitment_reply_can_pass_deterministic_checks(tmp_path) -> None:
    engine, _ = setup_engine(
        tmp_path, {"action": "reply", "text": "Haha, long time indeed! 😄", "reaction": None},
        relationship=Relationship.CLOSE_FRIEND,
    )
    result = engine.draft_for_inbound(
        make_message("long-time", "contact-1", "Long time! How are you?", 1),
        sender_kind=SenderKind.PERSONAL,
    )
    assert result.action is DraftAction.REPLY
    assert result.status is DraftStatus.READY



def test_live_generation_context_is_isolated_between_contacts(tmp_path) -> None:
    database = tmp_path / "shared.sqlite3"
    approved = ApprovedContactStore(database)
    approved.approve("friend-a")
    approved.approve("manager-b")
    profiles = ContactProfileStore(database)
    profiles.save(
        ContactCommunicationProfile.for_relationship("friend-a", Relationship.CLOSE_FRIEND)
    )
    profiles.save(
        ContactCommunicationProfile.for_relationship("manager-b", Relationship.MANAGER)
    )
    history = ConversationHistoryStore(database)
    history.add_message(
        provider="whatsapp-linked-device",
        contact_id="friend-a",
        message=ConversationMessage(
            message_id="a-owner",
            sender_id="owner",
            text="ONLY_FRIEND_A_STYLE",
            sent_at=datetime(2026, 12, 3, tzinfo=UTC),
            is_from_owner=True,
        ),
    )
    history.add_message(
        provider="whatsapp-linked-device",
        contact_id="manager-b",
        message=ConversationMessage(
            message_id="b-owner",
            sender_id="owner",
            text="ONLY_MANAGER_B_STYLE",
            sent_at=datetime(2026, 12, 3, tzinfo=UTC),
            is_from_owner=True,
        ),
    )
    generator = FakeGenerator(json.dumps({"action": "no_response", "reason": "test"}))
    engine = ConversationEngine(
        provider="whatsapp-linked-device",
        approved_contacts=approved,
        profiles=profiles,
        history=history,
        generator=generator,
    )

    engine.draft_for_inbound(
        make_message("a-inbound", "friend-a", "Hello friend", 1),
        sender_kind=SenderKind.PERSONAL,
    )
    engine.draft_for_inbound(
        make_message("b-inbound", "manager-b", "Hello manager", 1),
        sender_kind=SenderKind.PERSONAL,
    )

    friend_prompt, manager_prompt = generator.prompts
    assert "ONLY_FRIEND_A_STYLE" in friend_prompt
    assert "ONLY_MANAGER_B_STYLE" not in friend_prompt
    assert '"relationship": "close_friend"' in friend_prompt
    assert '"tone": "playful"' in friend_prompt
    assert "ONLY_MANAGER_B_STYLE" in manager_prompt
    assert "ONLY_FRIEND_A_STYLE" not in manager_prompt
    assert '"relationship": "manager"' in manager_prompt
    assert '"tone": "professional"' in manager_prompt



def test_emoji_only_message_does_not_prevent_processing_later_messages(tmp_path) -> None:
    database = tmp_path / "convomitra.sqlite3"
    approved = ApprovedContactStore(database)
    approved.approve("contact-1")
    profiles = ContactProfileStore(database)
    profiles.save(ContactCommunicationProfile.for_relationship("contact-1", Relationship.CLOSE_FRIEND))
    history = ConversationHistoryStore(database)
    generator = FakeGenerator(json.dumps({"action": "no_response", "reason": "emoji acknowledgement"}))
    engine = ConversationEngine(
        provider="test", approved_contacts=approved, profiles=profiles,
        history=history, generator=generator,
    )

    first = engine.draft_for_inbound(
        make_message("emoji", "contact-1", "❤️", 1),
        sender_kind=SenderKind.PERSONAL,
    )
    assert first.action is DraftAction.NO_RESPONSE

    generator.response = json.dumps({
        "action": "reply", "text": "I am here. What happened?", "reaction": None,
    })
    second = engine.draft_for_inbound(
        make_message("follow-up", "contact-1", "Are you there?", 2),
        sender_kind=SenderKind.PERSONAL,
    )
    assert second.action is DraftAction.REPLY
    assert second.status is DraftStatus.READY
    assert len(generator.prompts) == 2
    assert "❤️" in generator.prompts[1]


def test_prompt_uses_recent_learned_style_and_rechecks_relationship_context(tmp_path) -> None:
    engine, generator = setup_engine(
        tmp_path, {"action": "no_response", "reason": "test"},
        relationship=Relationship.CLOSE_FRIEND,
    )
    engine.learned_style_profile = {
        "sample_count": 80,
        "recent_sample_count": 30,
        "language": "english",
        "tone": "friendly_or_neutral",
        "emoji_usage": "occasional",
        "observations": ["Recent owner messages are shorter and less playful."],
    }
    engine.draft_for_inbound(
        make_message("latest", "contact-1", "Can we talk?", 1),
        sender_kind=SenderKind.PERSONAL,
    )
    prompt = generator.prompts[0]
    assert '"sample_count": 80' in prompt
    assert '"recent_sample_count": 30' in prompt
    assert '"language": "english"' in prompt
    assert "newer, explicit evidence" in prompt
    assert "Do not keep using an old close-friend" in prompt

def test_live_reply_context_excludes_messages_after_triggering_event(tmp_path) -> None:
    engine, generator = setup_engine(
        tmp_path, {"action": "no_response", "reason": "context boundary test"},
        relationship=Relationship.CLOSE_FRIEND,
    )
    future_owner = ConversationMessage(
        message_id="future-owner",
        sender_id="owner",
        text="FUTURE_OWNER_MESSAGE_MUST_NOT_APPEAR",
        sent_at=datetime(2026, 12, 3, tzinfo=UTC) + timedelta(minutes=2),
        is_from_owner=True,
    )
    future_contact = ConversationMessage(
        message_id="future-contact",
        sender_id="contact-1",
        text="FUTURE_CONTACT_MESSAGE_MUST_NOT_APPEAR",
        sent_at=datetime(2026, 12, 3, tzinfo=UTC) + timedelta(minutes=3),
        is_from_owner=False,
    )
    engine.history.add_message(
        provider="test", contact_id="contact-1", message=future_owner,
    )
    engine.history.add_message(
        provider="test", contact_id="contact-1", message=future_contact,
    )

    current = make_message("current", "contact-1", "CURRENT_TRIGGER_MESSAGE", 1)
    engine.draft_for_inbound(current, sender_kind=SenderKind.PERSONAL)

    prompt = generator.prompts[0]
    assert "CURRENT_TRIGGER_MESSAGE" in prompt
    assert "FUTURE_OWNER_MESSAGE_MUST_NOT_APPEAR" not in prompt
    assert "FUTURE_CONTACT_MESSAGE_MUST_NOT_APPEAR" not in prompt

