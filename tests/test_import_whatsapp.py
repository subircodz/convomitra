# ruff: noqa: I001
# ruff: noqa: I001
from pathlib import Path

import pytest

from convomitra.core.contacts import ApprovedContactStore
from convomitra.core.conversation_history import ConversationHistoryStore
from convomitra.import_whatsapp import import_preview, parse_whatsapp_export


EXPORT = """03/12/26, 1:42 am - 🥰 Rinki: Buji palu
03/12/26, 1:43 am - Subir Sutradhar: Koro koro
continued owner message
03/12/26, 1:44 am - 🥰 Rinki: Krtei asi
03/12/26, 1:45 am - Someone Else: Not part of this chat
"""


def test_whatsapp_export_requires_explicit_author_mapping_and_preserves_direction() -> None:
    preview = parse_whatsapp_export(
        EXPORT,
        owner_name="Subir Sutradhar",
        contact_name="🥰 Rinki",
        contact_id="friend-1",
    )

    assert preview.owner_messages == 1
    assert preview.contact_messages == 2
    assert preview.unknown_senders == ("Someone Else",)
    owner = next(item for item in preview.messages if item.is_from_owner)
    assert owner.text == "Koro koro\ncontinued owner message"
    assert owner.sender_id == "owner"


def test_whatsapp_export_import_requires_candidate_and_is_idempotent(tmp_path: Path) -> None:
    database = tmp_path / "convomitra.sqlite3"
    preview = parse_whatsapp_export(
        EXPORT,
        owner_name="Subir Sutradhar",
        contact_name="🥰 Rinki",
        contact_id="friend-1",
    )

    with pytest.raises(ValueError, match="candidate list"):
        import_preview(preview, database_path=database, contact_id="friend-1")

    ApprovedContactStore(database).approve("friend-1")
    assert import_preview(preview, database_path=database, contact_id="friend-1") == (3, 0)
    assert import_preview(preview, database_path=database, contact_id="friend-1") == (0, 3)

    history = ConversationHistoryStore(database)
    assert len(history.get_recent(provider="local", contact_id="friend-1", limit=10)) == 3
    assert len(history.get_recent_owner_messages(provider="local", contact_id="friend-1")) == 1
