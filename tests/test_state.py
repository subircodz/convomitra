import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from convomitra.core.state import ProcessedMessageStore


def test_first_claim_succeeds_and_duplicate_is_rejected(tmp_path) -> None:
    store = ProcessedMessageStore(tmp_path / "state.sqlite3")

    assert store.claim_message("test-provider", "message-1") is True
    assert store.claim_message("test-provider", "message-1") is False


def test_same_message_id_from_different_providers_is_distinct(tmp_path) -> None:
    store = ProcessedMessageStore(tmp_path / "state.sqlite3")

    assert store.claim_message("provider-a", "message-1") is True
    assert store.claim_message("provider-b", "message-1") is True


def test_claim_survives_store_recreation(tmp_path) -> None:
    database_path = tmp_path / "state.sqlite3"
    first_store = ProcessedMessageStore(database_path)
    assert first_store.claim_message("test-provider", "message-persisted") is True

    reopened_store = ProcessedMessageStore(database_path)
    assert reopened_store.claim_message("test-provider", "message-persisted") is False
    assert reopened_store.get_status("test-provider", "message-persisted") == "processing"


def test_only_one_concurrent_worker_can_claim_message(tmp_path) -> None:
    database_path = tmp_path / "concurrent.sqlite3"
    ProcessedMessageStore(database_path)

    def attempt_claim(_: int) -> bool:
        return ProcessedMessageStore(database_path).claim_message(
            "test-provider", "same-message"
        )

    with ThreadPoolExecutor(max_workers=12) as executor:
        results = list(executor.map(attempt_claim, range(24)))

    assert results.count(True) == 1
    assert results.count(False) == 23


def test_completion_changes_status_once(tmp_path) -> None:
    store = ProcessedMessageStore(tmp_path / "state.sqlite3")
    assert store.claim_message("test-provider", "message-1") is True

    assert store.mark_completed("test-provider", "message-1") is True
    assert store.get_status("test-provider", "message-1") == "completed"
    assert store.mark_completed("test-provider", "message-1") is False
    assert store.claim_message("test-provider", "message-1") is False


def test_completion_requires_existing_claim(tmp_path) -> None:
    store = ProcessedMessageStore(tmp_path / "state.sqlite3")
    assert store.mark_completed("test-provider", "missing-message") is False


def test_blank_identifiers_are_rejected(tmp_path) -> None:
    store = ProcessedMessageStore(tmp_path / "state.sqlite3")
    with pytest.raises(ValueError, match="provider"):
        store.claim_message(" ", "message-1")
    with pytest.raises(ValueError, match="message_id"):
        store.claim_message("test-provider", "")


def test_database_parent_directory_is_created(tmp_path) -> None:
    database_path = tmp_path / "nested" / "state.sqlite3"
    store = ProcessedMessageStore(database_path)
    assert store.claim_message("test-provider", "message-1") is True
    assert database_path.exists()


def test_outbound_authorization_can_be_reserved_only_once(tmp_path) -> None:
    store = ProcessedMessageStore(tmp_path / "state.sqlite3")
    assert store.claim_message("test-provider", "message-1") is True

    assert store.authorize_outbound_once("test-provider", "message-1") is True
    assert store.authorize_outbound_once("test-provider", "message-1") is False


def test_outbound_authorization_requires_an_uncompleted_claim(tmp_path) -> None:
    store = ProcessedMessageStore(tmp_path / "state.sqlite3")
    assert store.authorize_outbound_once("test-provider", "missing") is False
    store.claim_message("test-provider", "message-1")
    assert store.mark_completed("test-provider", "message-1") is True
    assert store.authorize_outbound_once("test-provider", "message-1") is False


def test_existing_message_table_is_migrated_for_outbound_authorization(tmp_path) -> None:
    database_path = tmp_path / "legacy.sqlite3"
    connection = sqlite3.connect(database_path)
    try:
        connection.execute(
            """
            CREATE TABLE processed_messages (
                provider TEXT NOT NULL,
                message_id TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'processing',
                claimed_at TEXT NOT NULL,
                completed_at TEXT,
                PRIMARY KEY (provider, message_id)
            )
            """
        )
        connection.commit()
    finally:
        connection.close()

    store = ProcessedMessageStore(database_path)
    assert store.claim_message("test-provider", "new-message") is True
    assert store.authorize_outbound_once("test-provider", "new-message") is True
    assert store.authorize_outbound_once("test-provider", "new-message") is False
