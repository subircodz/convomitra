"""Deterministic rules for configured WhatsApp group messages."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from convomitra.core.schedule import WeeklySchedule


class ConversationType(StrEnum):
    GROUP = "group"
    PRIVATE = "private"


class DecisionReason(StrEnum):
    ALLOWED = "allowed"
    AUTOMATION_DISABLED = "automation_disabled"
    NOT_A_GROUP_MESSAGE = "not_a_group_message"
    GROUP_NOT_CONFIGURED = "group_not_configured"
    OUTSIDE_SCHEDULE = "outside_schedule"
    REQUIRED_KEYWORDS_NOT_FOUND = "required_keywords_not_found"


@dataclass(frozen=True, slots=True)
class InboundMessage:
    """Provider-independent subset of an inbound message."""

    message_id: str
    conversation_id: str
    sender_id: str
    conversation_type: ConversationType
    text: str
    received_at: datetime


@dataclass(frozen=True, slots=True)
class GroupMonitorConfig:
    """Owner-controlled settings for the group message rule."""

    enabled: bool = False
    allowed_group_ids: frozenset[str] = frozenset()
    schedule: WeeklySchedule = WeeklySchedule()
    required_keywords: tuple[str, ...] = ("Demo", "Python")

    def __post_init__(self) -> None:
        if not isinstance(self.enabled, bool):
            raise ValueError("enabled must be a boolean.")
        if not isinstance(self.required_keywords, tuple) or not self.required_keywords:
            raise ValueError("required_keywords must be a non-empty tuple of strings.")
        if any(
            not isinstance(keyword, str) or not keyword.strip()
            for keyword in self.required_keywords
        ):
            raise ValueError("required_keywords must contain non-empty strings.")
        normalized = tuple(keyword.strip() for keyword in self.required_keywords)
        if len({keyword.casefold() for keyword in normalized}) != len(normalized):
            raise ValueError("required_keywords must not contain duplicates.")
        object.__setattr__(self, "required_keywords", normalized)


@dataclass(frozen=True, slots=True)
class PolicyDecision:
    allowed: bool
    reason: DecisionReason


_REQUIRED_TERM_PATTERNS = (
    re.compile(r"\bdemo\b", re.IGNORECASE),
    re.compile(r"\bpython\b", re.IGNORECASE),
)


def contains_required_terms(
    message_text: str,
    required_keywords: tuple[str, ...] = ("Demo", "Python"),
) -> bool:
    """Require every configured keyword or phrase in this one message."""
    if not isinstance(message_text, str):
        return False
    if not isinstance(required_keywords, tuple) or not required_keywords:
        return False

    for keyword in required_keywords:
        if not isinstance(keyword, str) or not keyword.strip():
            return False
        words = keyword.strip().split()
        phrase_pattern = r"\\s+".join(re.escape(word) for word in words)
        pattern = re.compile(
            rf"(?<!\\w){phrase_pattern}(?!\\w)",
            re.IGNORECASE,
        )
        if pattern.search(message_text) is None:
            return False
    return True

def evaluate_group_message(
    message: InboundMessage,
    config: GroupMonitorConfig,
) -> PolicyDecision:
    """Evaluate group eligibility without sending a message or calling an AI model."""
    if not config.enabled:
        return PolicyDecision(False, DecisionReason.AUTOMATION_DISABLED)
    if message.conversation_type is not ConversationType.GROUP:
        return PolicyDecision(False, DecisionReason.NOT_A_GROUP_MESSAGE)
    if message.conversation_id not in config.allowed_group_ids:
        return PolicyDecision(False, DecisionReason.GROUP_NOT_CONFIGURED)
    if not config.schedule.is_active(message.received_at):
        return PolicyDecision(False, DecisionReason.OUTSIDE_SCHEDULE)
    if not contains_required_terms(message.text):
        return PolicyDecision(False, DecisionReason.REQUIRED_TERMS_NOT_FOUND)
    return PolicyDecision(True, DecisionReason.ALLOWED)
