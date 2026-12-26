from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from convomitra.core.audit import AuditLog
from convomitra.core.contact_policy import SenderKind
from convomitra.core.contacts import ApprovedContactStore
from convomitra.core.cooldowns import CooldownStore
from convomitra.core.emergency_stop import EmergencyStopStore
from convomitra.core.group_rules import (
    ConversationType,
    GroupMonitorConfig,
    InboundMessage,
)
from convomitra.core.outbound_policy import (
    OutboundAuthorizationConfig,
    OutboundDecisionReason,
    OutboundIntent,
    OutboundPolicyGuard,
)
from convomitra.core.schedule import WeeklySchedule
from convomitra.core.state import ProcessedMessageStore


def build_guard(tmp_path, *, enabled=True, contact_cooldown=60, rule_cooldown=120):
    database_path = tmp_path / "state.sqlite3"
    message_store = ProcessedMessageStore(database_path)
    contact_store = ApprovedContactStore(database_path)
    cooldown_store = CooldownStore(database_path)
    emergency_stop = EmergencyStopStore(database_path)
    audit_log = AuditLog(database_path)
    emergency_stop.deactivate("test_setup")
    group_config = GroupMonitorConfig(
        enabled=True,
        allowed_group_ids=frozenset({"group-1"}),
        schedule=WeeklySchedule(
            start_time=datetime.strptime("00:00", "%H:%M").time(),
            end_time=datetime.strptime("23:59", "%H:%M").time(),
            timezone_name="Asia/Kolkata",
        ),
    )
    guard = OutboundPolicyGuard(
        config=OutboundAuthorizationConfig(
            enabled=enabled,
            contact_cooldown_seconds=contact_cooldown,
            rule_cooldown_seconds=rule_cooldown,
        ),
        group_config=group_config,
        message_store=message_store,
        contact_store=contact_store,
        cooldown_store=cooldown_store,
        emergency_stop=emergency_stop,
        audit_log=audit_log,
    )
    return guard, message_store, contact_store, emergency_stop, audit_log


def make_message(conversation_type=ConversationType.GROUP, *, text="Demo Python"):
    return InboundMessage(
        message_id="message-1",
        conversation_id="group-1" if conversation_type is ConversationType.GROUP else "chat-1",
        sender_id="sender-1",
        conversation_type=conversation_type,
        text=text,
        received_at=datetime(2026, 12, 3, 10, 0, tzinfo=ZoneInfo("Asia/Kolkata")),
    )


def test_group_reply_requires_all_checks_and_is_audited(tmp_path) -> None:
    guard, message_store, _, _, audit_log = build_guard(tmp_path)
    message = make_message()
    message_store.claim_message("test-provider", message.message_id)

    decision = guard.evaluate(
        OutboundIntent(
            message=message,
            provider="test-provider",
            recipient_id=message.sender_id,
            sender_kind=SenderKind.PERSONAL,
        )
    )

    assert decision.allowed is True
    assert decision.reason is OutboundDecisionReason.ALLOWED
    assert audit_log.list_events()[0].reason == "allowed"


def test_private_reply_requires_persistently_approved_personal_contact(tmp_path) -> None:
    guard, message_store, contact_store, _, _ = build_guard(tmp_path)
    message = make_message(ConversationType.PRIVATE)
    message_store.claim_message("test-provider", message.message_id)
    contact_store.approve(message.sender_id)

    decision = guard.evaluate(
        OutboundIntent(
            message=message,
            provider="test-provider",
            recipient_id=message.sender_id,
            sender_kind=SenderKind.PERSONAL,
        )
    )
    assert decision.allowed is True


def test_private_reply_from_unapproved_contact_is_blocked(tmp_path) -> None:
    guard, message_store, _, _, _ = build_guard(tmp_path)
    message = make_message(ConversationType.PRIVATE)
    message_store.claim_message("test-provider", message.message_id)

    decision = guard.evaluate(
        OutboundIntent(
            message=message,
            provider="test-provider",
            recipient_id=message.sender_id,
            sender_kind=SenderKind.PERSONAL,
        )
    )
    assert decision.reason is OutboundDecisionReason.CONTACT_POLICY_REJECTED


def test_emergency_stop_blocks_even_valid_group_reply(tmp_path) -> None:
    guard, message_store, _, emergency_stop, _ = build_guard(tmp_path)
    emergency_stop.activate("test_pause")
    message = make_message()
    message_store.claim_message("test-provider", message.message_id)

    decision = guard.evaluate(
        OutboundIntent(
            message=message,
            provider="test-provider",
            recipient_id=message.sender_id,
            sender_kind=SenderKind.PERSONAL,
        )
    )
    assert decision.reason is OutboundDecisionReason.EMERGENCY_STOP_ACTIVE


def test_disabled_automation_blocks_valid_group_reply(tmp_path) -> None:
    guard, message_store, _, _, _ = build_guard(tmp_path, enabled=False)
    message = make_message()
    message_store.claim_message("test-provider", message.message_id)

    decision = guard.evaluate(
        OutboundIntent(
            message=message,
            provider="test-provider",
            recipient_id=message.sender_id,
            sender_kind=SenderKind.PERSONAL,
        )
    )
    assert decision.reason is OutboundDecisionReason.AUTOMATION_DISABLED


def test_reply_cannot_be_redirected_to_another_recipient(tmp_path) -> None:
    guard, message_store, _, _, _ = build_guard(tmp_path)
    message = make_message()
    message_store.claim_message("test-provider", message.message_id)

    decision = guard.evaluate(
        OutboundIntent(
            message=message,
            provider="test-provider",
            recipient_id="different-person",
            sender_kind=SenderKind.PERSONAL,
        )
    )
    assert decision.reason is OutboundDecisionReason.RECIPIENT_MISMATCH


def test_unclaimed_inbound_message_cannot_trigger_reply(tmp_path) -> None:
    guard, _, _, _, _ = build_guard(tmp_path)
    message = make_message()

    decision = guard.evaluate(
        OutboundIntent(
            message=message,
            provider="test-provider",
            recipient_id=message.sender_id,
            sender_kind=SenderKind.PERSONAL,
        )
    )
    assert decision.reason is OutboundDecisionReason.MESSAGE_NOT_CLAIMED


def test_group_sender_with_unknown_classification_is_blocked(tmp_path) -> None:
    guard, message_store, _, _, _ = build_guard(tmp_path)
    message = make_message()
    message_store.claim_message("test-provider", message.message_id)

    decision = guard.evaluate(
        OutboundIntent(
            message=message,
            provider="test-provider",
            recipient_id=message.sender_id,
            sender_kind=SenderKind.UNKNOWN,
        )
    )
    assert decision.reason is OutboundDecisionReason.SENDER_NOT_PERSONAL


def test_group_message_without_both_terms_is_blocked(tmp_path) -> None:
    guard, message_store, _, _, _ = build_guard(tmp_path)
    message = make_message(text="Python help please")
    message_store.claim_message("test-provider", message.message_id)

    decision = guard.evaluate(
        OutboundIntent(
            message=message,
            provider="test-provider",
            recipient_id=message.sender_id,
            sender_kind=SenderKind.PERSONAL,
        )
    )
    assert decision.reason is OutboundDecisionReason.GROUP_POLICY_REJECTED


def test_second_reply_is_blocked_by_contact_cooldown(tmp_path) -> None:
    guard, message_store, _, _, _ = build_guard(tmp_path)
    first = make_message()
    message_store.claim_message("test-provider", first.message_id)
    first_decision = guard.evaluate(
        OutboundIntent(
            message=first,
            provider="test-provider",
            recipient_id=first.sender_id,
            sender_kind=SenderKind.PERSONAL,
        )
    )
    assert first_decision.allowed is True

    second = InboundMessage(
        message_id="message-2",
        conversation_id=first.conversation_id,
        sender_id=first.sender_id,
        conversation_type=first.conversation_type,
        text=first.text,
        received_at=first.received_at,
    )
    message_store.claim_message("test-provider", second.message_id)
    second_decision = guard.evaluate(
        OutboundIntent(
            message=second,
            provider="test-provider",
            recipient_id=second.sender_id,
            sender_kind=SenderKind.PERSONAL,
        )
    )
    assert second_decision.reason is OutboundDecisionReason.COOLDOWN_ACTIVE


def test_invalid_cooldown_configuration_is_rejected() -> None:
    with pytest.raises(ValueError, match="contact_cooldown_seconds"):
        OutboundAuthorizationConfig(contact_cooldown_seconds=float("nan"))


def test_same_inbound_event_cannot_be_authorized_twice(tmp_path) -> None:
    guard, message_store, _, _, _ = build_guard(
        tmp_path, contact_cooldown=0, rule_cooldown=0
    )
    message = make_message()
    message_store.claim_message("test-provider", message.message_id)
    intent = OutboundIntent(
        message=message,
        provider="test-provider",
        recipient_id=message.sender_id,
        sender_kind=SenderKind.PERSONAL,
    )

    first = guard.evaluate(intent)
    second = guard.evaluate(intent)

    assert first.allowed is True
    assert second.reason is OutboundDecisionReason.MESSAGE_ALREADY_AUTHORIZED


def test_audit_storage_failure_blocks_authorization(tmp_path) -> None:
    guard, message_store, _, _, _ = build_guard(tmp_path)
    message = make_message()
    message_store.claim_message("test-provider", message.message_id)

    class BrokenAuditLog:
        def record_event(self, **_kwargs):
            raise OSError("audit database unavailable")

    guard.audit_log = BrokenAuditLog()
    decision = guard.evaluate(
        OutboundIntent(
            message=message,
            provider="test-provider",
            recipient_id=message.sender_id,
            sender_kind=SenderKind.PERSONAL,
        )
    )

    assert decision.reason is OutboundDecisionReason.AUDIT_UNAVAILABLE
