"""Central authorization checks for proposed outbound replies."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from convomitra.core.audit import AuditLog
from convomitra.core.contact_policy import (
    SenderKind,
    evaluate_private_contact,
)
from convomitra.core.contacts import ApprovedContactStore
from convomitra.core.cooldowns import CooldownStore
from convomitra.core.emergency_stop import EmergencyStopStore
from convomitra.core.group_rules import (
    ConversationType,
    GroupMonitorConfig,
    InboundMessage,
    evaluate_group_message,
)
from convomitra.core.state import ProcessedMessageStore


class OutboundDecisionReason(StrEnum):
    ALLOWED = "allowed"
    AUTOMATION_DISABLED = "automation_disabled"
    EMERGENCY_STOP_ACTIVE = "emergency_stop_active"
    INVALID_TRIGGER = "invalid_trigger"
    RECIPIENT_MISMATCH = "recipient_mismatch"
    GROUP_POLICY_REJECTED = "group_policy_rejected"
    CONTACT_POLICY_REJECTED = "contact_policy_rejected"
    SENDER_NOT_PERSONAL = "sender_not_personal"
    MESSAGE_NOT_CLAIMED = "message_not_claimed"
    MESSAGE_ALREADY_AUTHORIZED = "message_already_authorized"
    COOLDOWN_ACTIVE = "cooldown_active"
    STATE_UNAVAILABLE = "state_unavailable"
    AUDIT_UNAVAILABLE = "audit_unavailable"


@dataclass(frozen=True, slots=True)
class OutboundDecision:
    allowed: bool
    reason: OutboundDecisionReason


@dataclass(frozen=True, slots=True)
class OutboundAuthorizationConfig:
    """Owner-controlled settings for the central outbound authorization guard."""

    enabled: bool = False
    contact_cooldown_seconds: int | float = 0
    rule_cooldown_seconds: int | float = 0

    def __post_init__(self) -> None:
        if not isinstance(self.enabled, bool):
            raise ValueError("enabled must be a boolean.")
        for field_name, duration in (
            ("contact_cooldown_seconds", self.contact_cooldown_seconds),
            ("rule_cooldown_seconds", self.rule_cooldown_seconds),
        ):
            if (
                isinstance(duration, bool)
                or not isinstance(duration, (int, float))
                or not math.isfinite(duration)
                or duration < 0
            ):
                raise ValueError(f"{field_name} must be a non-negative finite number.")


@dataclass(frozen=True, slots=True)
class OutboundIntent:
    """A proposed reply tied to one normalized inbound event."""

    message: InboundMessage
    provider: str
    recipient_id: str
    sender_kind: SenderKind | None = None


class OutboundPolicyGuard:
    """The single policy gate an adapter must consult before sending.

    This class authorizes a proposed reply but does not send it. The provider
    adapter must not expose a separate send path that bypasses this guard.
    """

    _GROUP_RULE_ID = "configured_demo_python_group_rule"
    _PRIVATE_RULE_ID = "approved_private_contact_reply"

    def __init__(
        self,
        *,
        config: OutboundAuthorizationConfig,
        group_config: GroupMonitorConfig,
        message_store: ProcessedMessageStore,
        contact_store: ApprovedContactStore,
        cooldown_store: CooldownStore,
        emergency_stop: EmergencyStopStore,
        audit_log: AuditLog,
    ) -> None:
        self.config = config
        self.group_config = group_config
        self.message_store = message_store
        self.contact_store = contact_store
        self.cooldown_store = cooldown_store
        self.emergency_stop = emergency_stop
        self.audit_log = audit_log

    def _record(
        self,
        intent: OutboundIntent,
        decision: OutboundDecision,
    ) -> OutboundDecision:
        try:
            message = getattr(intent, "message", None)
            self.audit_log.record_event(
                event_type="outbound_authorization",
                decision="allowed" if decision.allowed else "blocked",
                reason=decision.reason.value,
                occurred_at=datetime.now().astimezone(),
                provider=getattr(intent, "provider", None),
                message_id=getattr(message, "message_id", None),
                sender_id=getattr(message, "sender_id", None),
                conversation_id=getattr(message, "conversation_id", None),
            )
        except Exception:
            return OutboundDecision(False, OutboundDecisionReason.AUDIT_UNAVAILABLE)
        return decision

    def evaluate(self, intent: OutboundIntent) -> OutboundDecision:
        """Authorize a reply only when every required policy check succeeds."""
        if not self.config.enabled:
            return self._record(
                intent,
                OutboundDecision(False, OutboundDecisionReason.AUTOMATION_DISABLED),
            )

        try:
            if self.emergency_stop.is_active():
                return self._record(
                    intent,
                    OutboundDecision(False, OutboundDecisionReason.EMERGENCY_STOP_ACTIVE),
                )
        except Exception:
            return self._record(
                intent,
                OutboundDecision(False, OutboundDecisionReason.EMERGENCY_STOP_ACTIVE),
            )

        message = intent.message
        if not isinstance(message, InboundMessage):
            return self._record(
                intent,
                OutboundDecision(False, OutboundDecisionReason.INVALID_TRIGGER),
            )
        if (
            not isinstance(intent.provider, str)
            or not intent.provider.strip()
            or not isinstance(intent.recipient_id, str)
            or not intent.recipient_id.strip()
            or not isinstance(message.message_id, str)
            or not message.message_id.strip()
            or not isinstance(message.sender_id, str)
            or not message.sender_id.strip()
            or not isinstance(message.conversation_id, str)
            or not message.conversation_id.strip()
        ):
            return self._record(
                intent,
                OutboundDecision(False, OutboundDecisionReason.INVALID_TRIGGER),
            )

        if intent.recipient_id != message.sender_id:
            return self._record(
                intent,
                OutboundDecision(False, OutboundDecisionReason.RECIPIENT_MISMATCH),
            )

        if message.conversation_type is ConversationType.GROUP:
            try:
                group_decision = evaluate_group_message(message, self.group_config)
            except Exception:
                return self._record(
                    intent,
                    OutboundDecision(False, OutboundDecisionReason.GROUP_POLICY_REJECTED),
                )
            if not group_decision.allowed:
                return self._record(
                    intent,
                    OutboundDecision(False, OutboundDecisionReason.GROUP_POLICY_REJECTED),
                )
            if intent.sender_kind is not SenderKind.PERSONAL:
                return self._record(
                    intent,
                    OutboundDecision(False, OutboundDecisionReason.SENDER_NOT_PERSONAL),
                )
            rule_id = self._GROUP_RULE_ID
        elif message.conversation_type is ConversationType.PRIVATE:
            try:
                is_approved = self.contact_store.is_approved(message.sender_id)
            except Exception:
                return self._record(
                    intent,
                    OutboundDecision(False, OutboundDecisionReason.STATE_UNAVAILABLE),
                )
            contact_decision = evaluate_private_contact(
                is_private_message=True,
                sender_kind=intent.sender_kind,
                is_approved=is_approved,
            )
            if not contact_decision.allowed:
                return self._record(
                    intent,
                    OutboundDecision(False, OutboundDecisionReason.CONTACT_POLICY_REJECTED),
                )
            rule_id = self._PRIVATE_RULE_ID
        else:
            return self._record(
                intent,
                OutboundDecision(False, OutboundDecisionReason.INVALID_TRIGGER),
            )

        try:
            if self.message_store.get_status(intent.provider, message.message_id) != "processing":
                return self._record(
                    intent,
                    OutboundDecision(False, OutboundDecisionReason.MESSAGE_NOT_CLAIMED),
                )
            acquired = self.cooldown_store.try_acquire_many(
                (
                    ("contact", message.sender_id, self.config.contact_cooldown_seconds),
                    ("rule", rule_id, self.config.rule_cooldown_seconds),
                )
            )
        except Exception:
            return self._record(
                intent,
                OutboundDecision(False, OutboundDecisionReason.STATE_UNAVAILABLE),
            )

        if not acquired:
            return self._record(
                intent,
                OutboundDecision(False, OutboundDecisionReason.COOLDOWN_ACTIVE),
            )

        try:
            authorized = self.message_store.authorize_outbound_once(
                intent.provider, message.message_id
            )
        except Exception:
            return self._record(
                intent,
                OutboundDecision(False, OutboundDecisionReason.STATE_UNAVAILABLE),
            )
        if not authorized:
            return self._record(
                intent,
                OutboundDecision(
                    False, OutboundDecisionReason.MESSAGE_ALREADY_AUTHORIZED
                ),
            )

        return self._record(intent, OutboundDecision(True, OutboundDecisionReason.ALLOWED))
