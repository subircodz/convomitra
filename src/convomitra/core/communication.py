"""Provider-independent communication profiles and conversation context."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from convomitra.core.validation import require_non_empty_string


class Relationship(StrEnum):
    ELDER = "elder"
    MANAGER = "manager"
    COLLEAGUE = "colleague"
    FRIEND = "friend"
    CLOSE_FRIEND = "close_friend"
    PARTNER = "partner"
    FAMILY = "family"
    OTHER = "other"


class CommunicationTone(StrEnum):
    RESPECTFUL = "respectful"
    PROFESSIONAL = "professional"
    FRIENDLY = "friendly"
    CASUAL = "casual"
    PLAYFUL = "playful"


class LanguagePreference(StrEnum):
    AUTO = "auto"
    ENGLISH = "english"
    HINGLISH = "hinglish"
    ROMANISED_BENGALI = "romanised_bengali"
    ASSAMESE = "assamese"
    ROMANISED_ASSAMESE = "romanised_assamese"
    MY_STYLE = "my_style"


class AutonomyMode(StrEnum):
    CONSERVATIVE = "conservative"
    NATURAL = "natural"
    FULL = "full"


@dataclass(frozen=True, slots=True)
class ContactCommunicationProfile:
    """Owner-configured communication rules for one approved contact."""

    contact_id: str
    relationship: Relationship = Relationship.OTHER
    tone: CommunicationTone = CommunicationTone.RESPECTFUL
    language: LanguagePreference = LanguagePreference.AUTO
    allow_humour: bool = False
    allow_teasing: bool = False
    allow_reactions: bool = False
    autonomy: AutonomyMode = AutonomyMode.CONSERVATIVE
    special_instructions: str = ""

    def __post_init__(self) -> None:
        require_non_empty_string(self.contact_id, "contact_id")
        for field_name, enum_type in (
            ("relationship", Relationship),
            ("tone", CommunicationTone),
            ("language", LanguagePreference),
            ("autonomy", AutonomyMode),
        ):
            if not isinstance(getattr(self, field_name), enum_type):
                raise ValueError(f"{field_name} must be a {enum_type.__name__} value.")
        for field_name in ("allow_humour", "allow_teasing", "allow_reactions"):
            if not isinstance(getattr(self, field_name), bool):
                raise ValueError(f"{field_name} must be a boolean.")
        if self.allow_teasing and not self.allow_humour:
            raise ValueError("allow_teasing requires allow_humour to be enabled.")
        if not isinstance(self.special_instructions, str):
            raise ValueError("special_instructions must be a string.")
        if len(self.special_instructions) > 1000:
            raise ValueError("special_instructions must be 1000 characters or fewer.")

    @classmethod
    def for_relationship(
        cls,
        contact_id: str,
        relationship: Relationship,
    ) -> ContactCommunicationProfile:
        """Create safe relationship defaults without guessing a contact's role."""
        defaults = {
            Relationship.ELDER: (
                CommunicationTone.RESPECTFUL, False, False, True
            ),
            Relationship.MANAGER: (
                CommunicationTone.PROFESSIONAL, False, False, False
            ),
            Relationship.COLLEAGUE: (
                CommunicationTone.FRIENDLY, False, False, True
            ),
            Relationship.FRIEND: (
                CommunicationTone.CASUAL, True, False, True
            ),
            Relationship.CLOSE_FRIEND: (
                CommunicationTone.PLAYFUL, True, True, True
            ),
            Relationship.PARTNER: (
                CommunicationTone.FRIENDLY, True, False, True
            ),
            Relationship.FAMILY: (
                CommunicationTone.FRIENDLY, False, False, True
            ),
            Relationship.OTHER: (
                CommunicationTone.RESPECTFUL, False, False, False
            ),
        }
        if not isinstance(relationship, Relationship):
            raise ValueError("relationship must be a Relationship value.")
        tone, humour, teasing, reactions = defaults[relationship]
        return cls(
            contact_id=contact_id,
            relationship=relationship,
            tone=tone,
            allow_humour=humour,
            allow_teasing=teasing,
            allow_reactions=reactions,
            autonomy=AutonomyMode.NATURAL,
        )


@dataclass(frozen=True, slots=True)
class ConversationMessage:
    """One actual message from the conversation history."""

    message_id: str
    sender_id: str
    text: str
    sent_at: datetime
    is_from_owner: bool

    def __post_init__(self) -> None:
        require_non_empty_string(self.message_id, "message_id")
        require_non_empty_string(self.sender_id, "sender_id")
        if not isinstance(self.text, str) or not self.text.strip():
            raise ValueError("text must be a non-empty string.")
        if not isinstance(self.sent_at, datetime) or self.sent_at.tzinfo is None:
            raise ValueError("sent_at must be a timezone-aware datetime.")
        if not isinstance(self.is_from_owner, bool):
            raise ValueError("is_from_owner must be a boolean.")


@dataclass(frozen=True, slots=True)
class ConversationContext:
    """A bounded, chronological history ending with the contact's inbound message."""

    contact_id: str
    messages: tuple[ConversationMessage, ...]
    profile: ContactCommunicationProfile

    def __post_init__(self) -> None:
        require_non_empty_string(self.contact_id, "contact_id")
        if not isinstance(self.profile, ContactCommunicationProfile):
            raise ValueError("profile must be a ContactCommunicationProfile.")
        if self.profile.contact_id != self.contact_id:
            raise ValueError("profile contact_id must match the conversation contact.")
        if not isinstance(self.messages, tuple) or not self.messages:
            raise ValueError("messages must be a non-empty tuple.")
        if any(not isinstance(item, ConversationMessage) for item in self.messages):
            raise ValueError("messages must contain ConversationMessage values.")
        timestamps = [item.sent_at for item in self.messages]
        if timestamps != sorted(timestamps):
            raise ValueError("messages must be in chronological order.")
        if any(
            not item.is_from_owner and item.sender_id != self.contact_id
            for item in self.messages
        ):
            raise ValueError("inbound messages must belong to the conversation contact.")
        latest = self.messages[-1]
        if latest.is_from_owner or latest.sender_id != self.contact_id:
            raise ValueError("context must end with an inbound message from the contact.")


def build_conversation_context(
    *,
    contact_id: str,
    history: tuple[ConversationMessage, ...],
    profile: ContactCommunicationProfile,
    max_messages: int = 20,
) -> ConversationContext:
    """Build context from real history, retaining the latest inbound exchange."""
    if isinstance(max_messages, bool) or not isinstance(max_messages, int) or max_messages < 1:
        raise ValueError("max_messages must be a positive integer.")
    if not isinstance(history, tuple):
        raise ValueError("history must be a tuple of ConversationMessage values.")
    bounded_history = history[-max_messages:]
    return ConversationContext(
        contact_id=contact_id,
        messages=bounded_history,
        profile=profile,
    )
