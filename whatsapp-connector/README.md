# CONVOMITRA WhatsApp connector (experimental)

The connector is a separate Node.js transport process. It pairs with WhatsApp through Linked Devices and exposes an authenticated API bound to 127.0.0.1. The Python dashboard reads that local API and uses the Python conversation engine to prepare context-aware reply drafts. The connector itself does not generate AI replies.

This uses the published @periskope/baileys package. It is an unofficial WhatsApp Web-compatible client, not a Meta-supported API. It may break when WhatsApp changes its protocol and may result in account restrictions. It is not ban-safe or risk-free.

## Implemented behavior

- QR pairing through WhatsApp > Linked Devices > Link a Device.
- Private linked-device credential storage.
- Best-effort contact, chat, and message-history synchronisation.
- Local SQLite storage for contacts, chats, text/caption messages, and connector settings.
- Media download for supported incoming media from selected private contacts, with configurable retention.
- Authenticated local API for the Python dashboard to read contacts, chats, messages, and downloaded media.
- Contact selection and per-contact automatic-reply permission.
- Guarded message transport. The send endpoint rejects groups and unapproved recipients and checks global dispatch permission, Automatic mode, schedule, and daily distinct-contact limit.

The send endpoint is a low-level transport primitive, not permission for autonomous sending. The Python application must prepare and validate a draft before any permitted send call. Outbound dispatch is disabled by default.

## Requirements

- Node.js 20.6 or newer
- npm

## Install and run

From the repository root, create your private .env file as described in the root README. The npm start script reads that file so connector settings are consistent with the Python application.

From the whatsapp-connector directory, run npm ci, npm run typecheck, and npm start.

Scan the QR code displayed in the terminal. The connector creates its private .data directory automatically.

## Local API

The API binds only to 127.0.0.1:8765 by default and requires the Bearer token stored in .data/api-token. Do not expose it to the LAN or internet.

Every request requires an Authorization header with the local API token.

Endpoints include:

- GET /health
- GET /contacts
- GET /chats
- GET /chats/:jid/messages?limit=100
- GET /media
- GET /media/:message_key
- POST /contacts/:jid/candidate
- DELETE /contacts/:jid/candidate
- POST /contacts/:jid/auto-reply
- DELETE /contacts/:jid/auto-reply
- POST /messages with JSON containing chatJid and text

Synced contacts are not automatically authorised. Candidate selection and automatic-reply permission are separate checks.

## Defaults and safety controls

- CONVOMITRA_ENABLE_OUTBOUND_DISPATCH=false
- CONVOMITRA_TIMEZONE=Asia/Kolkata
- CONVOMITRA_ACTIVE_START=02:30
- CONVOMITRA_ACTIVE_END=07:30
- CONVOMITRA_MAX_NIGHTLY_CONTACTS=5
- CONVOMITRA_MEDIA_RETENTION_DAYS=7

The maximum distinct-contact limit is capped at five per local calendar day. A contact is counted when its first outbound attempt is reserved for that day; failed or ambiguous attempts still consume that contact's slot. Further messages to the same contact do not consume another distinct-contact slot.

The connector starts in Manual mode. Delivery requires the global opt-in environment switch, a selected and approved private contact, per-contact automatic replies enabled, Automatic mode, an active schedule window, and available daily contact capacity.

## Limitations and privacy

WhatsApp controls which history is synchronised; requesting full history does not guarantee every historical message will arrive. Historical media is not automatically backfilled. Downloading a media file does not mean that it has been interpreted or transcribed. Disappearing-message recovery, reactions, edits, and deletes are not guaranteed.

The local database contains private chat text. Protect the device, disk, database, media, and linked-device auth directory. Anyone who obtains linked-device credentials may be able to access the WhatsApp account. Never commit or share .data/.

Test with a secondary account first. Process only conversations you are authorised to access. Do not use this project for bulk messaging, unsolicited outreach, spam, or harassment. Review WhatsApp's current terms and applicable privacy laws.
