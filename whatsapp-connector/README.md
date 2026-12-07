# CONVOMITRA QR WhatsApp Connector (Experimental)

This sidecar uses the same broad linked-device approach documented by Periskope: pair a WhatsApp Web-compatible session by scanning a QR code, then persist contacts, chats and message-history events locally.

It uses Periskope's published @periskope/baileys package. This is an unofficial WhatsApp Web client, not a Meta-supported API. It may break when WhatsApp changes its protocol and cannot be described as ban-safe or risk-free.

## Implemented in this slice

- QR pairing through WhatsApp > Linked Devices > Link a Device.
- Persistent linked-device credentials.
- Requests full history sync and listens for history, contact, chat and message events.
- Stores contacts, chat metadata and text/caption messages in local SQLite.
- For explicitly selected private contacts, downloads incoming image, video, audio, document and sticker media to a private local folder; media files are deleted after the configured retention period (7 days by default).
- Lists synced contacts and lets the owner select/revoke auto-reply candidates.
- Exposes a local authenticated API to read chats and messages.
- Includes a guarded send endpoint that rejects groups and recipients not explicitly selected.

This connector is not yet connected to the Python conversation engine or dashboard. The send endpoint is a low-level transport primitive, not permission for autonomous sending. Python policy must approve and validate every draft before calling it.

WhatsApp controls what history is actually synchronised. Requesting full history does not guarantee every historical message will arrive. This first slice downloads media only from new inbound private messages after that contact has been selected. Historical media is not backfilled yet. Downloading a file is not the same as understanding it: image/video interpretation and voice-note transcription still need the separate media-understanding pipeline. Disappearing-message recovery, reactions, edits and deletes are not implemented.

## Run

Requires Node.js 20+ and npm.

    npm install
    npm run typecheck
    npm start

Scan the QR displayed in the terminal. Data is stored under .data/. Keep the auth directory private: anyone with linked-device credentials may be able to access the WhatsApp account. Never commit .data/.

The API binds only to 127.0.0.1 and requires the Bearer token in .data/api-token. Do not expose it to the LAN or internet.

## API

Every request requires Authorization: Bearer <token>.

- GET /health
- GET /contacts
- GET /chats
- GET /chats/:jid/messages?limit=100
- GET /media (downloaded media metadata)
- GET /media/:message_key (download the local media file)
- POST /contacts/:jid/candidate
- DELETE /contacts/:jid/candidate
- POST /messages with JSON {"chatJid":"...","text":"..."}

Synced contacts are not automatically authorised. Candidate selection is explicit. The send endpoint additionally refuses group JIDs.

## Risk and privacy

This is an unofficial linked-device integration. WhatsApp may restrict accounts using unofficial clients or automation. Test with a secondary account first, review current WhatsApp terms, and do not use for bulk or unsolicited messaging. No ban-proof guarantee exists.

The local database contains private chat text. Protect the device, disk, database and auth directory. Delete .data/ to remove the local connector database and linked-device session; pairing will then be required again.


## Overnight contact limit

The connector enforces a maximum of five distinct candidate contacts per local calendar day. It can be lowered with `CONVOMITRA_MAX_NIGHTLY_CONTACTS`, but values above five are clamped to five. A contact is counted when the connector reserves its first outbound attempt that day; failed/ambiguous attempts still consume that contact slot. Further messages to the same contact do not consume another distinct-contact slot.

The send endpoint also enforces the configured overnight window. Defaults:

- `CONVOMITRA_TIMEZONE=Asia/Kolkata`
- `CONVOMITRA_ACTIVE_START=02:30`
- `CONVOMITRA_ACTIVE_END=07:30`
- `CONVOMITRA_MAX_NIGHTLY_CONTACTS=5`
- `CONVOMITRA_MEDIA_RETENTION_DAYS=7`

This limit is independent of the size of the candidate list. You may select 15–20 candidates while the connector can contact at most five distinct people in one local day.
