# WhatsApp Linked-Device Connector Investigation

## Finding

Periskope publicly documents QR pairing as a linked device. It also publishes the npm package @periskope/baileys, whose package documentation describes a Baileys-based WhatsApp Web WebSocket client, QR pairing, credential persistence, and full-history sync options. This is strong evidence for the implementation family, not proof that Periskope's production deployment uses this exact package version for every function.

References:
- https://periskope.app/ai-info
- https://www.npmjs.com/package/@periskope/baileys
- https://github.com/periskope-org/baileys
- https://baileys.wiki/

## Implemented experimental connector slice

The separate Node.js sidecar in whatsapp-connector uses the published @periskope/baileys package. It is deliberately isolated from the Python conversation engine.

The connector:
- pairs through WhatsApp Linked Devices using a QR code;
- persists the linked-device auth state locally;
- requests full history sync;
- consumes messaging-history.set, contacts.upsert, contacts.update, chats.upsert and messages.upsert events;
- stores available contacts, chats and text/caption message records in local SQLite;
- exposes an authenticated localhost API for listing contacts/chats and reading stored chat messages;
- allows explicit candidate selection and revocation;
- exposes a low-level private-chat send endpoint that refuses group JIDs and non-candidate recipients.

## Important limits

A full-history sync option is a request, not a guarantee that WhatsApp will provide every message ever exchanged. The actual sync depends on WhatsApp's linked-device behaviour, account state, and protocol changes. Media binaries, voice transcription, sticker interpretation, disappearing messages, edits, deletes and reactions are not complete in this first slice.

This is an unofficial WhatsApp Web-compatible integration. It is not the official WhatsApp Business Platform, and there is no guarantee against account restrictions or bans. Use a secondary/test account first and review current WhatsApp terms and applicable privacy obligations.

## Security model

- Connector binds only to 127.0.0.1.
- Every API call requires a generated Bearer token stored in whatsapp-connector/.data/api-token.
- Session credentials and the local SQLite database live under whatsapp-connector/.data and are ignored by Git.
- Candidate selection is explicit; syncing a contact does not approve auto-replies.
- Group sends are disabled in this initial connector slice.
- The Python policy engine is not yet wired to the send endpoint. No autonomous message dispatch should be enabled until the Python engine makes and validates the decision, delivery state is reconciled, and integration tests pass.

## Next engineering steps

1. Run npm install and npm run typecheck on the target machine and resolve any package/API compatibility issues.
2. Verify QR pairing, reconnection, credential persistence, history batches, contact/chat sync and duplicate handling using a secondary account.
3. Add a Python connector client that imports synced messages into ConversationHistoryStore with correct owner/contact attribution and maps candidate selection to ApprovedContactStore.
4. Add integration tests for identity mapping, duplicate events, candidate revocation, group exclusion and send failures.
5. Only then connect the dashboard and enable a human-approved end-to-end send test.
