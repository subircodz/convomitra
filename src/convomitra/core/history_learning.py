"""Import selected linked-device history and build reviewable per-contact style profiles.

This module reads the connector database in read-only mode. It never selects contacts
implicitly, never treats received messages as owner style examples, and never sends data
to a hosted model.
"""
from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from convomitra.core.communication import ConversationMessage
from convomitra.core.contacts import ApprovedContactStore
from convomitra.core.conversation_history import ConversationHistoryStore

_PROVIDER = "whatsapp-linked-device"
_EMOJI = re.compile("[\\U0001F300-\\U0001FAFF\\U00002600-\\U000027BF]")
_PLAYFUL = re.compile(r"\b(lol|haha+|hehe+|lmao)\b|[😂🤣😜😉😘]", re.IGNORECASE)
_HINGLISH = {"hai", "hain", "ho", "kya", "kyun", "nahi", "nahin", "acha", "accha", "haan", "kar", "raha", "rahi", "karo", "kaise", "kal", "aaj"}
_BENGALI_ROMAN = {"ki", "korcho", "koro", "bhalo", "kemon", "ache", "achhe", "na", "ami", "tumi", "keno", "kothay", "hobe", "hocche", "korbo", "gecho"}
_ENGLISH_MARKERS = {"office", "work", "meeting", "call", "busy", "free", "today", "tomorrow", "please", "sorry", "okay", "fine", "good", "night", "morning", "later", "where", "what", "why", "when", "come", "going", "time", "love", "really", "just", "but", "and", "you", "are", "is", "not"}
_ASSAMESE_ROMAN = {"ki", "kora", "korisa", "koriso", "kene", "bhal", "bhalke", "ase", "aase", "moi", "tumi", "apuni", "nai", "hobo", "korim"}
_SENSITIVE = ("password", "passwd", "otp", "cvv", "bank account", "account number", "upi id", "medical report", "prescription", "diagnosis")
_EMAIL = re.compile(r"\b[\w.+-]+@[\w.-]+\.\w+\b")
_PHONE = re.compile(r"(?<!\w)(?:\+?\d[\d .()-]{7,}\d)(?!\w)")
_URL = re.compile(r"https?://\S+", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class SyncResult:
    selected_contacts: int
    imported_messages: int
    duplicate_messages: int
    skipped_messages: int
    owner_messages: int
    inbound_messages: int


def _safe_owner_example(value: str) -> bool:
    lowered = value.casefold()
    return (
        not any(marker in lowered for marker in _SENSITIVE)
        and _EMAIL.search(value) is None
        and _PHONE.search(value) is None
        and _URL.search(value) is None
        and "<media omitted>" not in lowered
        and "file attached" not in lowered
    )


def infer_style_profile(messages: tuple[ConversationMessage, ...]) -> dict[str, Any]:
    """Infer descriptive style observations from owner-authored messages only.

    Relationship identity is deliberately not guessed from text. Script ambiguity is
    surfaced instead of silently labelling Bengali text as Assamese or vice versa.
    """
    owner = [
        m for m in messages
        if m.is_from_owner
        and _safe_owner_example(m.text)
        and not m.text.startswith("[WhatsApp reaction:")
    ]
    # Keep the lifetime count, but let recent behaviour drive the current style estimate.
    examples = owner[-30:]
    displayed_examples = examples[-5:]
    if not examples:
        return {
            "evidence_level": "none",
            "sample_count": 0,
            "recent_sample_count": 0,
            "language": "unknown",
            "script": "unknown",
            "code_switching": "unknown",
            "tone": "unknown",
            "humour": "unknown",
            "emoji_usage": "unknown",
            "average_message_chars": 0,
            "relationship": "not_inferred",
            "observations": ["No eligible owner-authored messages were found."],
            "examples": [],
        }

    text = " ".join(m.text for m in examples)
    folded = text.casefold()
    words = re.findall(r"[a-zA-Z]+", folded)
    counts = Counter(words)
    latin = sum(1 for c in text if "LATIN" in unicodedata.name(c, ""))
    bengali = sum(1 for c in text if "BENGALI" in unicodedata.name(c, ""))
    other_letters = sum(1 for c in text if unicodedata.category(c).startswith("L"))
    emoji_messages = sum(bool(_EMOJI.search(m.text)) for m in examples)
    playful_messages = sum(bool(_PLAYFUL.search(m.text)) for m in examples)
    has_assamese_letter = any(c in text for c in "ৰৱ")
    roman_bengali = sum(counts[w] for w in _BENGALI_ROMAN)
    roman_assamese = sum(counts[w] for w in _ASSAMESE_ROMAN)
    hinglish = sum(counts[w] for w in _HINGLISH)
    if bengali:
        language = "assamese_script_likely" if has_assamese_letter else "bengali_or_assamese_script"
        script = "bengali_assamese"
    elif latin and other_letters and latin / max(other_letters, 1) > 0.8:
        if roman_bengali > roman_assamese and roman_bengali >= 2:
            language = "romanised_bengali"
        elif roman_assamese > roman_bengali and roman_assamese >= 2:
            language = "romanised_assamese"
        elif hinglish >= 2:
            language = "hinglish"
        else:
            language = "english_or_romanised_regional"
        script = "latin"
    else:
        language = "mixed_or_insufficient_evidence"
        script = "mixed_or_unknown"
    english_markers = sum(counts[word] for word in _ENGLISH_MARKERS)
    regional_tokens = roman_bengali + roman_assamese + hinglish
    script_switch = any(re.search(r"[\u0980-\u09FF]", m.text) for m in examples) and latin
    roman_switch = regional_tokens >= 2 and english_markers >= 1
    code_switching = "likely" if script_switch or roman_switch else "possible" if language in {"hinglish", "english_or_romanised_regional"} else "not_detected"
    tone = "playful" if playful_messages >= 2 else "friendly_or_neutral"
    humour = "repeated_examples" if playful_messages >= 2 else "not_established"
    emoji_usage = "frequent" if emoji_messages / len(examples) >= 0.5 else "occasional" if emoji_messages else "not_observed"
    avg_length = round(sum(len(m.text) for m in examples) / len(examples))
    observations = [
        f"Detected language pattern: {language.replace('_', ' ')}.",
        f"Detected script pattern: {script.replace('_', ' ')}.",
        f"Code-switching: {code_switching.replace('_', ' ')}.",
        f"Tone signal: {tone.replace('_', ' ')}; this is a writing-style observation, not a relationship label.",
        f"Emoji use: {emoji_usage}.",
        "Relationship is not inferred automatically; confirm it yourself if it matters.",
    ]
    return {
        "evidence_level": "owner_message_history",
        "sample_count": len(owner),
        "recent_sample_count": len(examples),
        "analysis_message_count": len(examples),
        "language": language,
        "script": script,
        "code_switching": code_switching,
        "tone": tone,
        "humour": humour,
        "emoji_usage": emoji_usage,
        "average_message_chars": avg_length,
        "relationship": "not_inferred",
        "observations": observations,
        "examples": [m.text[:240] for m in displayed_examples],
    }


class StyleProfileReviewStore:
    """Persist inferred evidence separately from owner-reviewed overrides."""

    def __init__(self, database_path: str | Path) -> None:
        self.path = Path(database_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS contact_style_reviews (
                    contact_id TEXT PRIMARY KEY,
                    inferred_json TEXT NOT NULL,
                    overrides_json TEXT NOT NULL DEFAULT '{}',
                    review_status TEXT NOT NULL DEFAULT 'pending',
                    updated_at TEXT NOT NULL
                )
            """)

    def save_inferred(self, contact_id: str, profile: dict[str, Any]) -> None:
        with sqlite3.connect(self.path) as db:
            db.execute("""
                INSERT INTO contact_style_reviews
                    (contact_id, inferred_json, overrides_json, review_status, updated_at)
                VALUES (?, ?, '{}', 'pending', ?)
                ON CONFLICT(contact_id) DO UPDATE SET
                    inferred_json=excluded.inferred_json,
                    updated_at=excluded.updated_at
            """, (contact_id, json.dumps(profile, ensure_ascii=False), datetime.now(UTC).isoformat()))

    def is_reviewed(self, contact_id: str) -> bool:
        """Return True only after the owner explicitly approves this contact profile."""
        with sqlite3.connect(self.path) as db:
            row = db.execute(
                "SELECT review_status FROM contact_style_reviews WHERE contact_id=?",
                (contact_id,),
            ).fetchone()
        return row is not None and row[0] == "approved"

    def list_reviews(self) -> list[dict[str, Any]]:
        with sqlite3.connect(self.path) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("SELECT * FROM contact_style_reviews ORDER BY updated_at DESC").fetchall()
        return [{
            "contact_id": row["contact_id"],
            "inferred": json.loads(row["inferred_json"]),
            "overrides": json.loads(row["overrides_json"]),
            "review_status": row["review_status"],
            "updated_at": row["updated_at"],
        } for row in rows]

    def review(self, contact_id: str, *, status: str, overrides: dict[str, Any] | None = None) -> None:
        if status not in {"pending", "approved"}:
            raise ValueError("status must be pending or approved")
        overrides = overrides or {}
        allowed = {
            "relationship": {"elder", "manager", "colleague", "friend", "close_friend", "partner", "family", "other"},
            "tone": {"respectful", "professional", "friendly", "casual", "playful"},
            "language": {"auto", "english", "hinglish", "romanised_bengali", "assamese", "romanised_assamese", "my_style"},
        }
        if not isinstance(overrides, dict):
            raise ValueError("overrides must be a JSON object")
        for key, value in overrides.items():
            if key not in allowed or not isinstance(value, str) or value not in allowed[key]:
                raise ValueError(f"Unsupported profile override: {key}")
        with sqlite3.connect(self.path) as db:
            cursor = db.execute("""
                UPDATE contact_style_reviews
                SET review_status=?, overrides_json=?, updated_at=?
                WHERE contact_id=?
            """, (status, json.dumps(overrides, ensure_ascii=False), datetime.now(UTC).isoformat(), contact_id))
            if cursor.rowcount != 1:
                raise KeyError(contact_id)


def sync_selected_history(
    *, connector_database: str | Path, application_database: str | Path,
    exclude_message_key: str | None = None,
    before_timestamp: int | None = None,
) -> SyncResult:
    """Import selected history, optionally stopping at the triggering event time."""
    connector_path = Path(connector_database).resolve()
    if not connector_path.is_file():
        raise FileNotFoundError(f"Connector database not found: {connector_path}")
    uri = f"file:{connector_path.as_posix()}?mode=ro"
    source = sqlite3.connect(uri, uri=True)
    source.row_factory = sqlite3.Row
    try:
        required = {"contacts", "chats", "messages", "candidates", "lid_pn_mappings"}
        present = {row[0] for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not required.issubset(present):
            raise RuntimeError("Connector database schema is incomplete.")
        candidates = source.execute("""
            SELECT c.jid, c.name, c.notify
            FROM candidates a
            JOIN contacts c ON c.jid=a.jid
            WHERE a.enabled=1
              AND (
                EXISTS (
                    SELECT 1 FROM chats direct_chat
                    WHERE direct_chat.jid=c.jid AND direct_chat.is_group=0
                )
                OR EXISTS (
                    SELECT 1
                    FROM lid_pn_mappings mapping
                    JOIN chats lid_chat ON lid_chat.jid=mapping.lid
                    WHERE mapping.pn=c.jid AND lid_chat.is_group=0
                )
              )
            ORDER BY c.jid
        """).fetchall()
        history = ConversationHistoryStore(application_database)
        approved = ApprovedContactStore(application_database)
        reviews = StyleProfileReviewStore(application_database)
        imported = duplicates = skipped = owner_count = inbound_count = 0
        for candidate in candidates:
            contact_id = str(candidate["jid"])
            chat_jids = source.execute("""
                SELECT jid FROM chats
                WHERE jid=? AND is_group=0
                UNION
                SELECT lid_chat.jid
                FROM lid_pn_mappings mapping
                JOIN chats lid_chat ON lid_chat.jid=mapping.lid
                WHERE mapping.pn=? AND lid_chat.is_group=0
                ORDER BY jid
            """, (contact_id, contact_id)).fetchall()
            rows = []
            for chat_row in chat_jids:
                rows.extend(source.execute("""
                    SELECT rowid AS source_order, message_key, sender_jid, from_me, timestamp, text
                    FROM messages
                    WHERE chat_jid=?
                      AND (? IS NULL OR message_key<>?)
                      AND (? IS NULL OR timestamp <= ?)
                    ORDER BY timestamp ASC, rowid ASC
                """, (
                    str(chat_row["jid"]), exclude_message_key, exclude_message_key,
                    before_timestamp, before_timestamp,
                )).fetchall())
            rows.sort(key=lambda row: (int(row["timestamp"]), int(row["source_order"])))
            for row in rows:
                text_value = str(row["text"] or "").strip()
                if not text_value:
                    skipped += 1
                    continue
                from_owner = bool(row["from_me"])
                sender_id = "owner" if from_owner else contact_id
                try:
                    stamp = datetime.fromtimestamp(int(row["timestamp"]), tz=UTC)
                    message = ConversationMessage(
                        message_id=str(row["message_key"]),
                        sender_id=sender_id,
                        text=text_value,
                        sent_at=stamp,
                        is_from_owner=from_owner,
                    )
                except (ValueError, TypeError, OverflowError, OSError):
                    skipped += 1
                    continue
                if history.add_message(provider=_PROVIDER, contact_id=contact_id, message=message):
                    imported += 1
                    owner_count += int(from_owner)
                    inbound_count += int(not from_owner)
                else:
                    duplicates += 1
            owner_messages = history.get_recent_owner_messages(
                provider=_PROVIDER, contact_id=contact_id, limit=None,
                at_or_before=(
                    datetime.fromtimestamp(before_timestamp, tz=UTC)
                    if before_timestamp is not None else None
                ),
            )
            reviews.save_inferred(contact_id, infer_style_profile(owner_messages))
            # Candidate selection and history import do not constitute profile approval.
            if reviews.is_reviewed(contact_id):
                approved.approve(contact_id)
            else:
                approved.revoke(contact_id)
        return SyncResult(
            selected_contacts=len(candidates),
            imported_messages=imported,
            duplicate_messages=duplicates,
            skipped_messages=skipped,
            owner_messages=owner_count,
            inbound_messages=inbound_count,
        )
    finally:
        source.close()
