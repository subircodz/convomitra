"""Automatic, contact-isolated writing-style evidence from conversation messages."""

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
        if item.is_from_owner
        and _is_safe_style_example(item.text)
        and not item.text.startswith("[WhatsApp reaction:")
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
        f"Typical message length in these examples: {round(sum(lengths) / len(lengths))} characters.",
        "Use the examples to match spelling, transliteration, punctuation, message length, and emoji habits.",
        "Do not copy personal facts, plans, or claims from examples into the reply.",
    ]
    if emoji_count:
        observations.append("Emoji appear in some owner-authored examples; use them only when contextually natural.")

    return {
        "evidence_level": "contact_history",
        "observations": observations,
        "owner_message_examples": examples,
    }



def build_contact_language_style_evidence(
    messages: tuple[ConversationMessage, ...],
    *,
    max_examples: int = 8,
) -> dict[str, object]:
    """Describe the contact's recent language/register without rewriting their words."""
    if isinstance(max_examples, bool) or not isinstance(max_examples, int) or max_examples < 1:
        raise ValueError("max_examples must be a positive integer.")
    contact_messages = [
        item for item in messages
        if not item.is_from_owner
        and _is_safe_style_example(item.text)
        and not item.text.startswith("[WhatsApp reaction:")
    ]
    examples = [item.text for item in contact_messages[-max_examples:]]
    if not examples:
        return {
            "evidence_level": "none",
            "register_signal": "unknown",
            "regional_colloquial_markers": [],
            "contact_message_examples": [],
        }

    text = " ".join(examples).casefold()
    tokens = set(re.findall(r"(?<![\w])[^\W_]+(?![\w])", text, re.UNICODE))
    tui_forms = {
        "tui", "tor", "toke", "toder", "koris", "korish", "korchis",
        "korchish", "achis", "aachis", "khabi", "khas",
    }
    tumi_forms = {
        "tumi", "tomar", "tomake", "tomader", "tumader", "tumar", "tumake", "koro", "korcho",
        "korchho", "acho", "achho", "khabe", "khao",
    }
    regional_markers = {
        "aaisilam", "aisilam", "aasilam", "aaisila", "aisila",
        "aaisilo", "aisilo", "gesilam", "gesila", "koisilam",
        "koisila", "asila", "asilam",
    }
    tui_count = len(tokens & tui_forms)
    tumi_count = len(tokens & tumi_forms)
    if tui_count and tumi_count:
        register = "mixed_or_context_dependent"
    elif tui_count:
        register = "tui_informal"
    elif tumi_count:
        register = "tumi"
    else:
        register = "not_enough_pronoun_evidence"

    return {
        "evidence_level": "recent_contact_history",
        "sample_count": len(examples),
        "register_signal": register,
        "regional_colloquial_markers": sorted(tokens & regional_markers),
        "contact_message_examples": examples,
        "observations": [
            "These are contact-authored examples. Match the contact's current Bengali register and colloquial grammar in the reply.",
            "Preserve regional vocabulary, transliteration, and verb conjugation when supported by the examples.",
            "Do not convert colloquial or regional Bengali into formal or textbook Bengali.",
            "Do not assume tui or tumi from the relationship label. Infer it from this contact's actual messages and recent context.",
            "If the evidence is mixed, follow the latest relevant messages rather than forcing one register.",
        ],
    }
