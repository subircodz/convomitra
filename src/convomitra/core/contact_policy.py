"""Deterministic policy for private messages from approved contacts."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class SenderKind(StrEnum):
    PERSONAL = "personal"
    BUSINESS = "business"
    UNKNOWN = "unknown"


class ContactDecisionReason(StrEnum):
    ALLOWED = "allowed"
    NOT_PRIVATE_MESSAGE = "not_private_message"
    BUSINESS_ACCOUNT = "business_account"
    SENDER_CLASSIFICATION_UNKNOWN = "sender_classification_unknown"
    CONTACT_NOT_APPROVED = "contact_not_approved"


@dataclass(frozen=True, slots=True)
class ContactDecision:
    allowed: bool
    reason: ContactDecisionReason


def evaluate_private_contact(
    *,
    is_private_message: bool,
    sender_kind: SenderKind,
    is_approved: bool,
) -> ContactDecision:
    """Allow only approved personal senders in private conversations.

    The provider adapter must map uncertain or missing sender metadata to
    SenderKind.UNKNOWN. This policy deliberately rejects that case.
    """
    if not is_private_message:
        return ContactDecision(False, ContactDecisionReason.NOT_PRIVATE_MESSAGE)
    if not isinstance(sender_kind, SenderKind):
        return ContactDecision(
            False, ContactDecisionReason.SENDER_CLASSIFICATION_UNKNOWN
        )
    if sender_kind is SenderKind.BUSINESS:
        return ContactDecision(False, ContactDecisionReason.BUSINESS_ACCOUNT)
    if sender_kind is SenderKind.UNKNOWN:
        return ContactDecision(
            False, ContactDecisionReason.SENDER_CLASSIFICATION_UNKNOWN
        )
    if not is_approved:
        return ContactDecision(False, ContactDecisionReason.CONTACT_NOT_APPROVED)
    return ContactDecision(True, ContactDecisionReason.ALLOWED)
