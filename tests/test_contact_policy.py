import pytest

from convomitra.core.contact_policy import (
    ContactDecisionReason,
    SenderKind,
    evaluate_private_contact,
)


@pytest.mark.parametrize(
    ("is_private", "sender_kind", "is_approved", "expected"),
    [
        (True, SenderKind.PERSONAL, True, ContactDecisionReason.ALLOWED),
        (
            False,
            SenderKind.PERSONAL,
            True,
            ContactDecisionReason.NOT_PRIVATE_MESSAGE,
        ),
        (
            True,
            SenderKind.BUSINESS,
            True,
            ContactDecisionReason.BUSINESS_ACCOUNT,
        ),
        (
            True,
            SenderKind.UNKNOWN,
            True,
            ContactDecisionReason.SENDER_CLASSIFICATION_UNKNOWN,
        ),
        (
            True,
            SenderKind.PERSONAL,
            False,
            ContactDecisionReason.CONTACT_NOT_APPROVED,
        ),
        (
            False,
            SenderKind.UNKNOWN,
            False,
            ContactDecisionReason.NOT_PRIVATE_MESSAGE,
        ),
    ],
)
def test_private_contact_policy(
    is_private: bool,
    sender_kind: SenderKind,
    is_approved: bool,
    expected: ContactDecisionReason,
) -> None:
    decision = evaluate_private_contact(
        is_private_message=is_private,
        sender_kind=sender_kind,
        is_approved=is_approved,
    )
    assert decision.reason is expected
    assert decision.allowed is (expected is ContactDecisionReason.ALLOWED)


def test_invalid_sender_classification_fails_closed() -> None:
    decision = evaluate_private_contact(
        is_private_message=True,
        sender_kind="personal",  # type: ignore[arg-type]
        is_approved=True,
    )
    assert decision.allowed is False
    assert decision.reason is ContactDecisionReason.SENDER_CLASSIFICATION_UNKNOWN
