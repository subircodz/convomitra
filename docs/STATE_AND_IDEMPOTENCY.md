# Message State and Deduplication

## Current implementation

The first state primitive is `ProcessedMessageStore`, backed by SQLite.

A message is identified by the pair:

- Provider name.
- Provider message identifier.

The pair is a primary key. The same message identifier from two different providers is treated as two different events.

## Claim lifecycle

1. The worker calls `claim_message(provider, message_id)` before doing any side effect.
2. SQLite starts an immediate write transaction.
3. The worker attempts an insert with a unique provider/message key.
4. The first worker receives `True`. Later or concurrent workers receive `False`.
5. After its work completes, the winning worker calls `mark_completed(...)`.

The store uses a separate connection per operation and SQLite WAL mode. The unique key and write transaction provide the concurrency boundary. This is not a distributed lock service and should not be shared over an unreliable network filesystem.

## Crash behavior and delivery guarantees

A claim is permanent in this initial version. If the process crashes after claiming but before completing its external action, the message remains in the `processing` state. It will not be automatically retried.

This is intentional for the first safety-focused implementation: it prevents an automatic retry from sending a duplicate message when the application cannot know whether a provider accepted the original send.

It does not provide exactly-once delivery. A local database cannot make a remote WhatsApp send and a local SQLite transaction atomic. A future retry design must account for provider idempotency keys, delivery receipts, and manual reconciliation of uncertain sends. Expiring claims without such a design could create duplicate outbound messages.

## Current limitations

- No automatic lease expiry or retry is implemented.
- No outbound messaging is implemented.
- The SQLite-backed approved-contact allowlist is implemented. Cooldown policy is not implemented yet.
- The database file is local application state and must not be committed to Git.
- The provider identifier must be stable and unique within that provider.

## Tests

The test suite covers first claim, duplicate claim, provider scoping, persistence after reopening the store, concurrent claim attempts, completion state, input validation, and database directory creation.


## Approved private contacts

The `ApprovedContactStore` stores explicitly approved sender identifiers in the same SQLite database. A contact is not approved unless the owner calls `approve(sender_id)`. Revocation disables the record instead of deleting it, and approval can be restored later.

The separate `evaluate_private_contact` policy permits a message only when all of these are true:

- The event is a private message.
- The sender is positively classified as personal.
- The sender identifier is currently approved.

Business accounts are rejected. Missing, uncertain, or invalid sender classification is rejected. The provider adapter is responsible for mapping absent or uncertain metadata to `SenderKind.UNKNOWN`; this policy does not attempt to infer account type from message text.

This is a provider-independent policy and storage layer. It does not yet connect to a WhatsApp contact list or send messages.


## Persistent cooldowns

The `CooldownStore` provides an atomic cooldown reservation keyed by a scope and subject identifier. Use separate scopes for independent controls, for example `contact` with a sender ID and `rule` with a rule ID. The duration is supplied by owner configuration; this implementation does not choose product defaults.

The first acquisition is allowed. A repeated acquisition is blocked until the configured number of seconds has elapsed. The exact boundary is inclusive: an action is allowed when elapsed time is equal to the cooldown duration. A zero-second duration disables waiting. Acquisitions are serialized with an immediate SQLite write transaction, so concurrent workers cannot both acquire the same cooldown at the same time.

The caller should acquire a cooldown immediately before attempting an outbound action. A failed send still consumes the cooldown in this conservative first version. This can delay a later retry, but avoids a rapid retry loop when provider delivery is uncertain. The store accepts an injected timezone-aware timestamp for deterministic tests and persists timestamps in UTC.

Cooldown reservation is not an outbound authorization guard by itself. The future central guard must check contact eligibility, trigger validity, duplicate state, cooldowns, automation state, and emergency stop together before the provider adapter can send.


## Metadata audit log

The `AuditLog` appends policy and processing metadata to SQLite. Each event records its type, decision, reason, timestamp, and optional provider/message/sender/conversation identifiers. The API intentionally has no message-text or generated-reply field, so ordinary audit calls cannot store conversation contents accidentally.

Events are returned newest first with a bounded result limit. Timestamps must be timezone-aware and are normalized to UTC. This first version does not implement retention, export, encryption at rest, or a dashboard. Sender and conversation identifiers can still be personal data, so the database file must be protected and retention requirements must be decided before production use.


## Global emergency stop

The `EmergencyStopStore` persists a global outbound stop flag in SQLite. A new database starts with the stop active. Releasing it requires an explicit call to `deactivate(reason)`; activating it again requires `activate(reason)`. Both transitions record a non-empty reason and timestamp.

If the control row is missing, reads fail closed and report the stop as active. Database read errors must also be treated by the future outbound guard as a block, never as permission to send. The provider adapter must check the state immediately before each send. This cannot recall an outbound message already handed to the provider, and it is not yet wired into an outbound authorization guard.


## Central outbound authorization

The `OutboundPolicyGuard` is the provider-independent authorization gate for proposed replies. It does not send messages. It re-evaluates the configured group rule itself, or checks the persistent approved-contact store and personal sender classification for private replies. It also verifies that the reply recipient is the sender of the inbound event, that the inbound event has an active processing claim, that global automation is enabled, and that the emergency stop is inactive.

Before allowing a reply, the guard atomically acquires both the sender cooldown and the relevant rule cooldown. It then reserves a single outbound authorization for the provider/message pair. A second authorization attempt for the same inbound event is rejected even when cooldown durations are zero. All authorization decisions are written to the metadata audit log. If required state or audit storage is unavailable, the guard blocks the reply.

The provider adapter must call this guard immediately before sending and must not expose a separate path that bypasses it. This repository does not yet contain a provider adapter or outbound send implementation, so the guard is not proof of a complete end-to-end sending system. The authorization reservation is at-most-once: if a process crashes after authorization but before sending, the event requires manual reconciliation rather than automatic retry.
