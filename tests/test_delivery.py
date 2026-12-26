import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from convomitra.core.delivery import DeliveryStatus, DeliveryStore


def make_store(tmp_path):
    return DeliveryStore(tmp_path / "state.sqlite3")


def test_create_delivery_is_idempotent_for_same_inbound_event(tmp_path) -> None:
    store = make_store(tmp_path)

    first = store.create("provider-a", "inbound-1", "contact-1")
    second = store.create("provider-a", "inbound-1", "contact-1")

    assert first.delivery_id == second.delivery_id
    assert first.idempotency_key == second.idempotency_key
    assert first.status is DeliveryStatus.PREPARED
    assert first.attempts == 0


def test_same_inbound_event_cannot_change_recipient(tmp_path) -> None:
    store = make_store(tmp_path)
    store.create("provider-a", "inbound-1", "contact-1")

    with pytest.raises(ValueError, match="different recipient"):
        store.create("provider-a", "inbound-1", "contact-2")


def test_confirmed_delivery_cannot_be_attempted_again(tmp_path) -> None:
    store = make_store(tmp_path)
    delivery = store.create("provider-a", "inbound-1", "contact-1")

    assert store.begin_attempt(delivery.delivery_id)
    assert store.mark_sent(delivery.delivery_id)
    assert not store.begin_attempt(delivery.delivery_id)
    assert store.get(delivery.delivery_id).status is DeliveryStatus.SENT


def test_definite_failure_can_be_retried(tmp_path) -> None:
    store = make_store(tmp_path)
    delivery = store.create("provider-a", "inbound-1", "contact-1")

    assert store.begin_attempt(delivery.delivery_id)
    assert store.mark_failed(delivery.delivery_id, "Provider rejected request")
    assert store.begin_attempt(delivery.delivery_id)
    assert store.get(delivery.delivery_id).attempts == 2


def test_ambiguous_failure_is_not_retried_without_provider_idempotency(
    tmp_path,
) -> None:
    store = make_store(tmp_path)
    delivery = store.create("provider-a", "inbound-1", "contact-1")

    assert store.begin_attempt(delivery.delivery_id)
    assert store.mark_unknown(delivery.delivery_id, "Request timed out")
    assert not store.begin_attempt(delivery.delivery_id)
    assert store.get(delivery.delivery_id).status is DeliveryStatus.UNKNOWN


def test_ambiguous_failure_can_retry_with_same_provider_idempotency_key(
    tmp_path,
) -> None:
    store = make_store(tmp_path)
    delivery = store.create("provider-a", "inbound-1", "contact-1")
    original_key = delivery.idempotency_key

    assert store.begin_attempt(delivery.delivery_id)
    assert store.mark_unknown(delivery.delivery_id, "Response was lost")
    assert store.begin_attempt(
        delivery.delivery_id,
        provider_supports_idempotency=True,
    )

    retried = store.get(delivery.delivery_id)
    assert retried.status is DeliveryStatus.SENDING
    assert retried.attempts == 2
    assert retried.idempotency_key == original_key


def test_unknown_delivery_can_be_reconciled_as_sent(tmp_path) -> None:
    store = make_store(tmp_path)
    delivery = store.create("provider-a", "inbound-1", "contact-1")

    assert store.begin_attempt(delivery.delivery_id)
    assert store.mark_unknown(delivery.delivery_id, "Timed out")
    assert store.mark_sent(delivery.delivery_id)
    assert store.get(delivery.delivery_id).status is DeliveryStatus.SENT


def test_unknown_delivery_requires_evidence_before_marking_not_delivered(
    tmp_path,
) -> None:
    store = make_store(tmp_path)
    delivery = store.create("provider-a", "inbound-1", "contact-1")

    assert store.begin_attempt(delivery.delivery_id)
    assert store.mark_unknown(delivery.delivery_id, "Timed out")
    with pytest.raises(ValueError, match="evidence"):
        store.confirm_not_delivered(delivery.delivery_id, " ")
    assert store.confirm_not_delivered(
        delivery.delivery_id,
        "Provider lookup confirms no message was accepted",
    )
    assert store.get(delivery.delivery_id).status is DeliveryStatus.FAILED


def test_process_restart_recovers_stale_sending_as_unknown(tmp_path) -> None:
    database_path = tmp_path / "state.sqlite3"
    first_store = DeliveryStore(database_path)
    delivery = first_store.create("provider-a", "inbound-1", "contact-1")
    assert first_store.begin_attempt(delivery.delivery_id)

    connection = sqlite3.connect(database_path)
    try:
        connection.execute(
            "UPDATE outbound_deliveries SET updated_at = ? WHERE delivery_id = ?",
            ("2000-01-01T00:00:00+00:00", delivery.delivery_id),
        )
        connection.commit()
    finally:
        connection.close()

    reopened_store = DeliveryStore(database_path)
    assert reopened_store.recover_interrupted_attempts() == 1
    assert reopened_store.get(delivery.delivery_id).status is DeliveryStatus.UNKNOWN
    assert not reopened_store.begin_attempt(delivery.delivery_id)


def test_recovery_does_not_interrupt_a_recent_active_attempt(tmp_path) -> None:
    store = make_store(tmp_path)
    delivery = store.create("provider-a", "inbound-1", "contact-1")
    assert store.begin_attempt(delivery.delivery_id)

    assert store.recover_interrupted_attempts(stale_after_seconds=300) == 0
    assert store.get(delivery.delivery_id).status is DeliveryStatus.SENDING


def test_only_one_concurrent_worker_can_begin_attempt(tmp_path) -> None:
    database_path = tmp_path / "state.sqlite3"
    store = DeliveryStore(database_path)
    delivery = store.create("provider-a", "inbound-1", "contact-1")

    def attempt(_: int) -> bool:
        return DeliveryStore(database_path).begin_attempt(delivery.delivery_id)

    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(attempt, range(16)))

    assert results.count(True) == 1
    assert results.count(False) == 15


def test_delivery_store_rejects_invalid_ids_and_blank_values(tmp_path) -> None:
    store = make_store(tmp_path)

    with pytest.raises(ValueError, match="provider"):
        store.create(" ", "inbound-1", "contact-1")
    with pytest.raises(ValueError, match="delivery_id"):
        store.get(0)


def test_failed_and_sent_states_are_terminal_without_reconciliation(tmp_path) -> None:
    store = make_store(tmp_path)
    delivery = store.create("provider-a", "inbound-1", "contact-1")

    assert store.begin_attempt(delivery.delivery_id)
    assert store.mark_failed(delivery.delivery_id, "Rejected")
    assert not store.mark_sent(delivery.delivery_id)
    assert not store.mark_unknown(delivery.delivery_id, "late timeout")
