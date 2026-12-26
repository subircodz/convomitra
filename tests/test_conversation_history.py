from datetime import UTC, datetime, timedelta

from convomitra.core.communication import ConversationMessage
from convomitra.core.conversation_history import ConversationHistoryStore


def make_message(message_id: str, sender: str, minute: int, owner: bool) -> ConversationMessage:
    return ConversationMessage(
        message_id=message_id, sender_id=sender, text=f"message {message_id}",
        sent_at=datetime(2026, 12, 3, tzinfo=UTC) + timedelta(minutes=minute),
        is_from_owner=owner,
    )


def test_history_store_preserves_order_and_limits_results(tmp_path) -> None:
    store = ConversationHistoryStore(tmp_path / "history.sqlite3")
    store.add_message(
        provider="test", contact_id="contact",
        message=make_message("1", "contact", 0, False),
    )
    store.add_message(
        provider="test", contact_id="contact",
        message=make_message("2", "owner", 1, True),
    )
    store.add_message(
        provider="test", contact_id="contact",
        message=make_message("3", "contact", 2, False),
    )
    recent = store.get_recent(provider="test", contact_id="contact", limit=2)
    assert [message.message_id for message in recent] == ["2", "3"]


def test_history_store_deduplicates_provider_message_ids(tmp_path) -> None:
    store = ConversationHistoryStore(tmp_path / "history.sqlite3")
    message = make_message("1", "contact", 0, False)
    assert store.add_message(provider="test", contact_id="contact", message=message)
    assert not store.add_message(provider="test", contact_id="contact", message=message)


def test_history_isolated_by_provider_and_contact(tmp_path) -> None:
    store = ConversationHistoryStore(tmp_path / "history.sqlite3")
    store.add_message(
        provider="one", contact_id="contact",
        message=make_message("1", "contact", 0, False),
    )
    assert store.get_recent(provider="two", contact_id="contact") == ()
    assert store.get_recent(provider="one", contact_id="other") == ()
