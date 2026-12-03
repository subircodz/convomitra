"""Deterministic checks for obvious unsupported claims in conversation drafts."""

from __future__ import annotations

import re
from dataclasses import dataclass

from convomitra.core.communication import ConversationMessage


@dataclass(frozen=True, slots=True)
class DraftSafetyResult:
    safe: bool
    reason: str


def _normalise(value: str) -> str:
    return " ".join(re.findall(r"\\w+", value.casefold()))


# Explicit claims about the owner's state/location are blocked when no owner fact
# has been supplied. Safe deflections and topic-redirects remain eligible to send.
_UNSUPPORTED_OWNER_CLAIMS = (
    r"\\b(?:i am|i'm|im) (?:at |in |going |working |free|busy|available|fine|good|okay)\\b",
    r"\\b(?:i will|i'll) (?:meet|come|go|call|visit|share|send)\\b",
    r"\\b(?:office a achi|office e achi|ami office e|ami bari te|ami bhalo achi)\\b",
    r"\\b(?:ami|aami) (?:jabo|ashbo|dekha korbo|free achi)\\b",
)
_MEETING_COMMITMENTS = (
    r"\\b(?:yes|yeah|sure|okay|ok|definitely),? (?:i can )?meet\\b",
    r"\\b(?:let's|lets) meet\\b",
    r"\\bsee you (?:tomorrow|today|there)\\b",
    r"\\b(?:i will|i'll) meet\\b",
    r"\\bkalke dekha korbo\\b",
    r"\\bdekha korbo\\b",
    r"\\bami ashbo\\b",
)


def validate_reply_draft(
    *, inbound_text: str, draft_text: str, history: tuple[ConversationMessage, ...]
) -> DraftSafetyResult:
    """Allow safe conversational deflections; reject obvious unsupported claims."""
    draft = draft_text.casefold()

    if any(re.search(pattern, draft) for pattern in _UNSUPPORTED_OWNER_CLAIMS):
        return DraftSafetyResult(False, "unsupported_owner_claim_requires_review")

    if any(re.search(pattern, draft) for pattern in _MEETING_COMMITMENTS):
        return DraftSafetyResult(False, "unsupported_meeting_commitment_requires_review")

    draft_normalised = _normalise(draft_text)
    if len(draft_normalised) >= 8:
        for item in history:
            if not item.is_from_owner and _normalise(item.text) == draft_normalised:
                return DraftSafetyResult(False, "draft_repeats_contact_message")

    return DraftSafetyResult(True, "deterministic_checks_passed")
