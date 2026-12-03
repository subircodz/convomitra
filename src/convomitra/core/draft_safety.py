"""Conservative deterministic checks for unsafe conversation drafts."""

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


# These patterns intentionally cover a small, explicit set of common phrasings.
# Unknown or unsupported language patterns are not claimed to be detected.
_OWNER_STATE_QUESTIONS = (
    r"\\bwhat are you doing\\b",
    r"\\bwhere are you\\b",
    r"\\bare you (?:at|in) (?:the )?(?:office|home|work)\\b",
    r"\\bare you free\\b",
    r"\\bki koro\\b",
    r"\\bkothay acho\\b",
    r"\\bkothay achis\\b",
    r"\\boffice a niki\\b",
    r"\\bbasay niki\\b",
)
_MEETING_REQUESTS = (
    r"\\bmeet (?:me )?(?:tomorrow|today|later)\\b",
    r"\\bcan we meet\\b",
    r"\\bshall we meet\\b",
    r"\\bkalke dekha korbi\\b",
    r"\\bkal dekha korbi\\b",
    r"\\bdekha korbi\\b",
    r"\\bdekha korbo\\b",
)
_UNSUPPORTED_OWNER_CLAIMS = (
    r"\\b(?:i am|i'm|im) (?:at |in |going |working |free|busy|available|fine|good|okay)\\b",
    r"\\b(?:i will|i'll) (?:meet|come|go|call|visit|share|send)\\b",
    r"\\b(?:office a achi|office e achi|ami office e|ami bari te|ami bhalo achi)\\b",
    r"\\b(?:ami|aami) (?:jabo|ashbo|dekha korbo|free achi)\\b",
)


def validate_reply_draft(
    *, inbound_text: str, draft_text: str, history: tuple[ConversationMessage, ...]
) -> DraftSafetyResult:
    """Reject obvious unsupported claims, unknown-state answers, and copied turns."""
    inbound = inbound_text.casefold()
    draft = draft_text.casefold()

    if any(re.search(pattern, inbound) for pattern in _OWNER_STATE_QUESTIONS):
        return DraftSafetyResult(False, "owner_state_unknown_requires_review")

    if any(re.search(pattern, inbound) for pattern in _MEETING_REQUESTS):
        return DraftSafetyResult(False, "meeting_decision_requires_owner_review")

    if any(re.search(pattern, draft) for pattern in _UNSUPPORTED_OWNER_CLAIMS):
        return DraftSafetyResult(False, "unsupported_owner_claim_requires_review")

    draft_normalised = _normalise(draft_text)
    if len(draft_normalised) >= 8:
        for item in history:
            if not item.is_from_owner and _normalise(item.text) == draft_normalised:
                return DraftSafetyResult(False, "draft_repeats_contact_message")

    return DraftSafetyResult(True, "deterministic_checks_passed")
