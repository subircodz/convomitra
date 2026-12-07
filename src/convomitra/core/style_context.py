"""Automatic, contact-isolated writing-style evidence from confirmed owner messages."""

from __future__ import annotations

import re

from convomitra.core.communication import ConversationMessage

_SENSITIVE_MARKERS = (
    "password", "passwd", "otp", "one time password", "cvv", "pin",
    "bank account", "account number", "upi id", "medical report",
    "prescription", "diagnosis", "salary", "loan amount",
)
_EMAIL = re.compile(r"\b[\w.+-]+@[\w.-]+\.\w+\b")
_PHONE = re.compile(r"(?<!\w)(?:\+?\d[\d .()-]{7,}\d)(?!\w)")
_URL = re.compile(r"https?://\S+", re.IGNORECASE)


def _is_safe_style_example(text: str) -> bool:
    lowered = text.casefold()
    return (
        not any(marker in lowered for marker in _SENSITIVE_MARKERS)
        and _EMAIL.search(text) is None
        and _PHONE.search(text) is None
        and _URL.search(text) is None
        and "<media omitted>" not in lowered
        and "file attached" not in lowered
    )


def build_contact_style_evidence(
    messages: tuple[ConversationMessage, ...],
    *,
    max_examples: int = 5,
) -> dict[str, object]:
    """Build bounded style evidence using only owner-authored messages in this chat.

    This is prompt-time inference, not model training or a persistent learned profile.
    """
    if isinstance(max_examples, bool) or not isinstance(max_examples, int) or max_examples < 1:
        raise ValueError("max_examples must be a positive integer.")
    owner_messages = [
        item for item in messages
        if item.is_from_owner and _is_safe_style_example(item.text)
    ]
    examples = [item.text for item in owner_messages[-max_examples:]]
    if not examples:
        return {
            "evidence_level": "none",
            "observations": ["No eligible owner-authored style examples are available."],
            "owner_message_examples": [],
        }

    lengths = [len(text) for text in examples]
    emoji_count = sum(
        1 for text in examples
        if any(ord(char) > 0x1F000 for char in text)
    )
    observations = [
        (
            "Typical message length in these examples: "
            f"{round(sum(lengths) / len(lengths))} characters."
        ),
        (
            "Use the examples to match spelling, transliteration, punctuation, "
            "message length, and emoji habits."
        ),
        "Do not copy personal facts, plans, or claims from examples into the reply.",
    ]
    if emoji_count:
        observations.append(
            "Emoji appear in some owner-authored examples; use them only "
            "when contextually natural."
        )

    return {
        "evidence_level": "contact_history",
        "observations": observations,
        "owner_message_examples": examples,
    }
