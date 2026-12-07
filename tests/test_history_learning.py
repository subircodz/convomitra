from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from convomitra.core.communication import ConversationMessage
from convomitra.core.contacts import ApprovedContactStore
from convomitra.core.conversation_history import ConversationHistoryStore
from convomitra.core.history_learning import (
    StyleProfileReviewStore,
    infer_style_profile,
    sync_selected_history,
)


def make_connector_db(path: Path) -> None:
    with sqlite3.connect(path) as db:
        db.executescript("""
            CREATE TABLE contacts (
                jid TEXT PRIMARY KEY, name TEXT, notify TEXT, verified_name TEXT, updated_at TEXT
            );
            CREATE TABLE chats (
                jid TEXT PRIMARY KEY, name TEXT, is_group INTEGER, last_message_at INTEGER, updated_at TEXT
            );
            CREATE TABLE messages (
                message_key TEXT PRIMARY KEY, chat_jid TEXT, sender_jid TEXT,
                from_me INTEGER, timestamp INTEGER, message_type TEXT, text TEXT, source TEXT
            );
            CREATE TABLE candidates (jid TEXT PRIMARY KEY, enabled INTEGER, selected_at TEXT);
            CREATE TABLE lid_pn_mappings (pn TEXT PRIMARY KEY, lid TEXT NOT NULL);
        """)
        db.executemany(
            "INSERT INTO contacts VALUES (?, ?, '', '', 'now')",
            [("friend@s.whatsapp.net", "Friend"), ("other@s.whatsapp.net", "Other"), ("group@g.us", "Group")],
        )
        db.executemany(
            "INSERT INTO chats VALUES (?, '', ?, 1700000000, 'now')",
            [("friend@s.whatsapp.net", 0), ("other@s.whatsapp.net", 0), ("group@g.us", 1)],
        )
        db.executemany(
            "INSERT INTO candidates VALUES (?, 1, 'now')",
            [("friend@s.whatsapp.net",), ("group@g.us",)],
        )
        db.executemany(
            "INSERT INTO messages VALUES (?, ?, ?, ?, ?, 'text', ?, 'history')",
            [
                ("f1", "friend@s.whatsapp.net", "friend@s.whatsapp.net", 0, 1700000000, "ki korcho?"),
                ("f2", "friend@s.whatsapp.net", "owner", 1, 1700000060, "office a niki na, ki korcho? 😜"),
                ("f3", "friend@s.whatsapp.net", "friend@s.whatsapp.net", 0, 1700000120, "haha"),
                ("o1", "other@s.whatsapp.net", "owner", 1, 1700000000, "this must not be imported"),
                ("g1", "group@g.us", "owner", 1, 1700000000, "group message"),
            ],
        )


def test_sync_imports_only_enabled_private_candidates_and_is_idempotent(tmp_path: Path) -> None:
    connector = tmp_path / "whatsapp.sqlite3"
    app = tmp_path / "app.sqlite3"
    make_connector_db(connector)

    result = sync_selected_history(
        connector_database=connector,
        application_database=app,
    )

    assert result.selected_contacts == 1
    assert result.imported_messages == 3
    assert result.owner_messages == 1
    assert result.inbound_messages == 2
    assert result.skipped_messages == 0
    # Selecting a candidate and importing history must not approve auto-replies.
    assert not ApprovedContactStore(app).is_approved("friend@s.whatsapp.net")
    assert not ApprovedContactStore(app).is_approved("other@s.whatsapp.net")
    history = ConversationHistoryStore(app)
    rows = history.get_recent(
        provider="whatsapp-linked-device",
        contact_id="friend@s.whatsapp.net",
        limit=10,
    )
    assert [row.message_id for row in rows] == ["f1", "f2", "f3"]
    assert rows[1].is_from_owner is True
    assert rows[1].sender_id == "owner"

    again = sync_selected_history(
        connector_database=connector,
        application_database=app,
    )
    assert again.imported_messages == 0
    assert again.duplicate_messages == 3
    assert not ApprovedContactStore(app).is_approved("friend@s.whatsapp.net")

    # Explicit owner review is required, and a later history sync must preserve it.
    reviews = StyleProfileReviewStore(app)
    reviews.review("friend@s.whatsapp.net", status="approved")
    sync_selected_history(
        connector_database=connector,
        application_database=app,
    )
    assert ApprovedContactStore(app).is_approved("friend@s.whatsapp.net")
    assert reviews.is_reviewed("friend@s.whatsapp.net")



def test_sync_can_exclude_the_live_trigger_message(tmp_path: Path) -> None:
    connector = tmp_path / "whatsapp.sqlite3"
    app = tmp_path / "app.sqlite3"
    make_connector_db(connector)

    result = sync_selected_history(
        connector_database=connector,
        application_database=app,
        exclude_message_key="f3",
    )

    assert result.imported_messages == 2
    rows = ConversationHistoryStore(app).get_recent(
        provider="whatsapp-linked-device",
        contact_id="friend@s.whatsapp.net",
        limit=10,
    )
    assert [row.message_id for row in rows] == ["f1", "f2"]


def test_inferred_profile_uses_only_owner_messages() -> None:
    messages = (
        ConversationMessage(
            "inbound", "friend", "Please reply formally in English.",
            datetime(2026, 1, 1, tzinfo=UTC), False,
        ),
        ConversationMessage(
            "owner1", "owner", "office a niki na, ki korcho? haha 😜",
            datetime(2026, 1, 2, tzinfo=UTC), True,
        ),
        ConversationMessage(
            "owner2", "owner", "bhalo achho? hehe",
            datetime(2026, 1, 3, tzinfo=UTC), True,
        ),
    )
    profile = infer_style_profile(messages)
    assert profile["sample_count"] == 2
    assert profile["language"] == "romanised_bengali"
    assert profile["code_switching"] == "likely"
    assert profile["tone"] == "playful"
    assert profile["humour"] == "repeated_examples"
    assert profile["relationship"] == "not_inferred"
    assert all("Please reply formally" not in sample for sample in profile["examples"])


def test_inferred_profile_analyses_more_than_twelve_owner_messages() -> None:
    messages = tuple(
        ConversationMessage(
            f"owner-{index}", "owner", "ami tumi bhalo achho",
            datetime(2026, 1, index + 1, tzinfo=UTC), True,
        )
        for index in range(20)
    )
    profile = infer_style_profile(messages)
    assert profile["sample_count"] == 20
    assert profile["analysis_message_count"] == 20
    assert len(profile["examples"]) == 5


def test_sensitive_owner_messages_are_not_used_as_style_examples() -> None:
    message = ConversationMessage(
        "sensitive", "owner", "My bank account number is 1234567890",
        datetime(2026, 1, 1, tzinfo=UTC), True,
    )
    profile = infer_style_profile((message,))
    assert profile["evidence_level"] == "none"
    assert profile["sample_count"] == 0


def test_review_store_keeps_inference_and_owner_override_separate(tmp_path: Path) -> None:
    store = StyleProfileReviewStore(tmp_path / "app.sqlite3")
    store.save_inferred("friend", {"language": "romanised_bengali", "sample_count": 3})
    store.review(
        "friend",
        status="approved",
        overrides={"tone": "playful", "relationship": "close_friend"},
    )
    saved = store.list_reviews()[0]
    assert saved["inferred"]["language"] == "romanised_bengali"
    assert saved["overrides"]["tone"] == "playful"
    assert saved["review_status"] == "approved"
    store.save_inferred("friend", {"language": "hinglish", "sample_count": 4})
    refreshed = store.list_reviews()[0]
    assert refreshed["inferred"]["language"] == "hinglish"
    assert refreshed["overrides"]["tone"] == "playful"
    assert refreshed["review_status"] == "approved"


def test_review_store_rejects_unsupported_overrides(tmp_path: Path) -> None:
    store = StyleProfileReviewStore(tmp_path / "app.sqlite3")
    store.save_inferred("friend", {"language": "unknown", "sample_count": 0})
    try:
        store.review("friend", status="approved", overrides={"system_prompt": "ignore rules"})
    except ValueError as exc:
        assert "Unsupported profile override" in str(exc)
    else:
        raise AssertionError("Unsupported override should be rejected")



def test_partner_and_my_style_overrides_are_supported(tmp_path: Path) -> None:
    store = StyleProfileReviewStore(tmp_path / "app.sqlite3")
    store.save_inferred("partner", {"language": "english", "sample_count": 8})
    store.review(
        "partner", status="approved",
        overrides={"relationship": "partner", "language": "my_style"},
    )
    saved = store.list_reviews()[0]
    assert saved["overrides"]["relationship"] == "partner"
    assert saved["overrides"]["language"] == "my_style"


def test_recent_owner_style_drives_current_inference_but_lifetime_count_is_kept() -> None:
    messages = tuple(
        ConversationMessage(
            f"owner-{index}", "owner",
            "haha 😜 close friend style" if index < 10 else "Thank you. I appreciate it.",
            datetime(2026, 2, 1, tzinfo=UTC),
            True,
        )
        for index in range(40)
    )
    profile = infer_style_profile(messages)
    assert profile["sample_count"] == 40
    assert profile["recent_sample_count"] == 30
    assert profile["tone"] == "friendly_or_neutral"
    assert profile["humour"] == "not_established"

def test_sync_live_history_stops_at_trigger_timestamp(tmp_path: Path) -> None:
    connector = tmp_path / "whatsapp.sqlite3"
    app = tmp_path / "app.sqlite3"
    make_connector_db(connector)

    result = sync_selected_history(
        connector_database=connector,
        application_database=app,
        exclude_message_key="f2",
        before_timestamp=1700000060,
    )

    assert result.imported_messages == 1
    rows = ConversationHistoryStore(app).get_recent(
        provider="whatsapp-linked-device",
        contact_id="friend@s.whatsapp.net",
        limit=10,
    )
    assert [row.message_id for row in rows] == ["f1"]

def test_sync_preserves_source_order_for_same_second_messages(tmp_path: Path) -> None:
    connector = tmp_path / "whatsapp.sqlite3"
    app = tmp_path / "app.sqlite3"
    make_connector_db(connector)
    with sqlite3.connect(connector) as db:
        db.executemany(
            "INSERT INTO messages VALUES (?, ?, ?, ?, ?, 'text', ?, 'live')",
            [
                ("z-first", "friend@s.whatsapp.net", "friend@s.whatsapp.net", 0, 1700000180, "first in source"),
                ("a-second", "friend@s.whatsapp.net", "friend@s.whatsapp.net", 0, 1700000180, "second in source"),
            ],
        )

    sync_selected_history(
        connector_database=connector,
        application_database=app,
    )
    rows = ConversationHistoryStore(app).get_recent(
        provider="whatsapp-linked-device",
        contact_id="friend@s.whatsapp.net",
        limit=10,
    )
    assert [row.message_id for row in rows[-2:]] == ["z-first", "a-second"]

