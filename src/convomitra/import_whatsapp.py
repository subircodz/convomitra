"""Import a selected two-person WhatsApp text export into local conversation history."""

from __future__ import annotations

import argparse
import hashlib
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from convomitra.core.communication import ConversationMessage
from convomitra.core.contacts import ApprovedContactStore
from convomitra.core.conversation_history import ConversationHistoryStore

_MESSAGE_START = re.compile(
    r"^(?P<date>\d{1,2}/\d{1,2}/\d{2,4}),\s*"
    r"(?P<time>\d{1,2}:\d{2}\s*[ap]m)\s+-\s+(?P<body>.*)$",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class ImportPreview:
    messages: tuple[ConversationMessage, ...]
    owner_messages: int
    contact_messages: int
    unknown_senders: tuple[str, ...]
    unparsed_lines: int


def parse_whatsapp_export(
    text: str,
    *,
    owner_name: str,
    contact_name: str,
    contact_id: str,
    timezone_name: str = "Asia/Kolkata",
    date_format: str = "%d/%m/%y, %I:%M %p",
) -> ImportPreview:
    """Parse a WhatsApp Android text export after explicit author mapping."""
    if not owner_name.strip() or not contact_name.strip() or not contact_id.strip():
        raise ValueError("Owner name, contact name, and contact ID are required.")
    if owner_name == contact_name:
        raise ValueError("Owner and contact names must be different.")
    timezone = ZoneInfo(timezone_name)
    parsed: list[ConversationMessage] = []
    unknown: set[str] = set()
    unparsed = 0
    current: dict[str, object] | None = None

    def flush() -> None:
        nonlocal current
        if current is None:
            return
        sender_name = str(current["sender"])
        body = str(current["text"]).strip()
        if not body:
            current = None
            return
        if sender_name == owner_name:
            sender_id = "owner"
            is_owner = True
        elif sender_name == contact_name:
            sender_id = contact_id
            is_owner = False
        else:
            unknown.add(sender_name)
            current = None
            return
        timestamp = current["timestamp"]
        index = int(current["index"])
        identity = f"{contact_id}\0{index}\0{timestamp}\0{sender_name}\0{body}"
        message_id = hashlib.sha256(identity.encode("utf-8")).hexdigest()
        parsed.append(
            ConversationMessage(
                message_id=message_id,
                sender_id=sender_id,
                text=body,
                sent_at=timestamp,
                is_from_owner=is_owner,
            )
        )
        current = None

    for index, raw_line in enumerate(text.splitlines()):
        line = raw_line.replace("\u202f", " ").replace("\u00a0", " ").rstrip()
        match = _MESSAGE_START.match(line)
        if match:
            flush()
            stamp = f"{match.group('date')}, {match.group('time')}"
            try:
                timestamp = datetime.strptime(stamp, date_format).replace(tzinfo=timezone)
            except ValueError:
                unparsed += 1
                current = None
                continue
            body = match.group("body")
            if ": " not in body:
                unparsed += 1
                current = None
                continue
            sender, message_text = body.split(": ", 1)
            current = {
                "index": index,
                "timestamp": timestamp,
                "sender": sender,
                "text": message_text,
            }
        elif current is not None:
            current["text"] = f"{current['text']}\n{line}"

    flush()
    return ImportPreview(
        messages=tuple(parsed),
        owner_messages=sum(item.is_from_owner for item in parsed),
        contact_messages=sum(not item.is_from_owner for item in parsed),
        unknown_senders=tuple(sorted(unknown)),
        unparsed_lines=unparsed,
    )


def import_preview(
    preview: ImportPreview,
    *,
    database_path: str | Path,
    contact_id: str,
) -> tuple[int, int]:
    """Persist parsed messages only for a contact already on the candidate list."""
    candidates = ApprovedContactStore(database_path)
    if not candidates.is_approved(contact_id):
        raise ValueError("Contact is not on the candidate list. Add it before importing.")
    history = ConversationHistoryStore(database_path)
    inserted = sum(
        history.add_message(provider="local", contact_id=contact_id, message=message)
        for message in preview.messages
    )
    return inserted, len(preview.messages) - inserted


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Preview and import one WhatsApp text export into local CONVOMITRA history."
    )
    parser.add_argument("--file", type=Path, required=True)
    parser.add_argument(
        "--database",
        type=Path,
        default=Path.home() / ".local/share/convomitra/simulator.sqlite3",
    )
    parser.add_argument("--contact-id", required=True)
    parser.add_argument(
        "--owner-name",
        required=True,
        help="Exact author label used for your messages in the export.",
    )
    parser.add_argument(
        "--contact-name",
        required=True,
        help="Exact author label used for the selected contact.",
    )
    parser.add_argument("--timezone", default="Asia/Kolkata")
    parser.add_argument("--date-format", default="%d/%m/%y, %I:%M %p")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    preview = parse_whatsapp_export(
        args.file.read_text(encoding="utf-8-sig"),
        owner_name=args.owner_name,
        contact_name=args.contact_name,
        contact_id=args.contact_id,
        timezone_name=args.timezone,
        date_format=args.date_format,
    )
    print(f"Messages mapped to owner: {preview.owner_messages}")
    print(f"Messages mapped to contact: {preview.contact_messages}")
    print(f"Unknown sender labels skipped: {len(preview.unknown_senders)}")
    print(f"Unparsed lines: {preview.unparsed_lines}")
    if preview.unknown_senders:
        print("Unknown sender labels: " + ", ".join(preview.unknown_senders))
    if args.dry_run:
        print("Dry run only. No messages imported.")
        return
    confirmation = input("Import these messages into the local database? [y/N]: ").strip().lower()
    if confirmation not in {"y", "yes"}:
        print("Import cancelled.")
        return
    inserted, duplicates = import_preview(
        preview, database_path=args.database, contact_id=args.contact_id
    )
    print(f"Imported: {inserted}; already present: {duplicates}")


if __name__ == "__main__":
    main()
