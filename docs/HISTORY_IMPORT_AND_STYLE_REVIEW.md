# Linked-device history import and style review

## What is implemented

The Python importer reads the connector's SQLite database in read-only mode. It imports messages only for rows in the connector's explicit, enabled candidate list and only where the chat is private (is_group = 0). It preserves message IDs, sender direction, timestamps, and chronological order. Re-running the import is idempotent.

The importer writes to a separate application SQLite database. It does not modify or delete the connector database. The first import also adds those explicitly selected candidate IDs to the Python approved-contact store.

## Style profile inference

Profiles are derived only from owner-authored messages (from_me = 1) in that same contact's history. Incoming messages are imported for context but are never examples of the owner's style. Messages containing selected sensitive markers, email addresses, phone-like values, URLs, or media placeholders are excluded from style examples.

The first-pass profile describes:
- language and script signals, including Romanised Bengali, Romanised Assamese, Hinglish, and English-like patterns;
- possible code-switching;
- message length;
- playful-language signals and emoji frequency;
- a small number of owner-authored examples for review.

This is deterministic heuristic analysis, not model training. It cannot reliably infer every language or dialect from short text. Bengali and Assamese share a script; where the evidence is ambiguous the profile says so. Assamese-specific letters are only a weak signal, not a language guarantee.

Relationship is deliberately not inferred automatically. A message style alone cannot prove whether someone is an elder, manager, colleague, friend, or family member.

Inferred evidence and owner overrides are stored separately. Re-running analysis refreshes the inferred evidence and returns the review state to pending; it does not silently erase stored overrides. The owner can review and save relationship, tone, and language overrides in the dashboard.

## Start the dashboard

From the repository root:

    python -m pip install -e ".[dev]"

Start the connector in one terminal:

    cd whatsapp-connector
    npm install
    npm run typecheck
    npm start

Complete QR pairing when awake. The connector stores its SQLite database and API token under whatsapp-connector/.data/.

In another terminal, from the repository root:

    python -m convomitra.dashboard

Open http://127.0.0.1:8780. The dashboard binds to loopback only. It reads the connector token locally and never displays it. Select contacts, then click "Sync history & analyse selected". Only selected private candidates are imported.

Paths can be overridden with:
- CONVOMITRA_CONNECTOR_DB
- CONVOMITRA_CONNECTOR_TOKEN
- CONVOMITRA_APP_DB
- CONVOMITRA_CONNECTOR_URL
- CONVOMITRA_DASHBOARD_PORT

The default application database is ~/.local/share/convomitra/convomitra.sqlite3.

## Important boundaries

- QR pairing and real history sync must be tested on the owner's device.
- WhatsApp may provide only a limited history window. A successful sync is not proof that every old message was received.
- Historical media backfill is not implemented by this importer.
- This dashboard does not send WhatsApp messages.
- Inferred profile overrides are saved for review but are not yet wired into the live conversation prompt. That is a separate integration step.
- No message text is sent to NVIDIA or another hosted model by this importer or style analyser.
- The connector itself is unofficial and carries platform/account risk. No ban-safe guarantee is possible.
