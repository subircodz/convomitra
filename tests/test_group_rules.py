from datetime import datetime
from zoneinfo import ZoneInfo

from convomitra.core.group_rules import (
    ConversationType,
    DecisionReason,
    GroupMonitorConfig,
    InboundMessage,
    contains_required_terms,
    evaluate_group_message,
)
from convomitra.core.schedule import WeeklySchedule


IST = ZoneInfo("Asia/Kolkata")


def make_message(
    text: str,
    *,
    conversation_id: str = "configured-group",
    conversation_type: ConversationType = ConversationType.GROUP,
) -> InboundMessage:
    return InboundMessage(
        message_id="message-1",
        conversation_id=conversation_id,
        sender_id="sender-1",
        conversation_type=conversation_type,
        text=text,
        received_at=datetime(2026, 12, 3, 4, 0, tzinfo=IST),
    )


def test_both_terms_must_appear_in_same_message() -> None:
    assert contains_required_terms("I can give a Demo for Python.")
    assert not contains_required_terms("I can give a Demo.")
    assert not contains_required_terms("I can teach Python.")


def test_matching_is_case_insensitive() -> None:
    assert contains_required_terms("DEMO available for PYTHON students")
    assert contains_required_terms("demo for python")


def test_terms_are_matched_as_words() -> None:
    assert not contains_required_terms("Demonstration of Python")
    assert not contains_required_terms("Demo for Pythonic ideas")


def test_allowed_group_message_is_accepted() -> None:
    config = GroupMonitorConfig(
        enabled=True,
        allowed_group_ids=frozenset({"configured-group"}),
        schedule=WeeklySchedule(),
    )
    decision = evaluate_group_message(make_message("Demo for Python"), config)
    assert decision.allowed
    assert decision.reason is DecisionReason.ALLOWED


def test_unconfigured_group_is_rejected() -> None:
    config = GroupMonitorConfig(
        enabled=True,
        allowed_group_ids=frozenset({"configured-group"}),
    )
    decision = evaluate_group_message(
        make_message("Demo for Python", conversation_id="other-group"), config
    )
    assert not decision.allowed
    assert decision.reason is DecisionReason.GROUP_NOT_CONFIGURED


def test_private_message_is_not_processed_by_group_rule() -> None:
    config = GroupMonitorConfig(
        enabled=True,
        allowed_group_ids=frozenset({"configured-group"}),
    )
    decision = evaluate_group_message(
        make_message("Demo for Python", conversation_type=ConversationType.PRIVATE),
        config,
    )
    assert not decision.allowed
    assert decision.reason is DecisionReason.NOT_A_GROUP_MESSAGE


def test_disabled_automation_rejects_message() -> None:
    config = GroupMonitorConfig(allowed_group_ids=frozenset({"configured-group"}))
    decision = evaluate_group_message(make_message("Demo for Python"), config)
    assert not decision.allowed
    assert decision.reason is DecisionReason.AUTOMATION_DISABLED


def test_message_without_both_terms_is_rejected() -> None:
    config = GroupMonitorConfig(
        enabled=True,
        allowed_group_ids=frozenset({"configured-group"}),
    )
    decision = evaluate_group_message(make_message("Demo available"), config)
    assert not decision.allowed
    assert decision.reason is DecisionReason.REQUIRED_TERMS_NOT_FOUND
