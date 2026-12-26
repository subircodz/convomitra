# CONVOMITRA project status and roadmap

## Supported scope today

CONVOMITRA is experimental, self-hosted, single-owner software. Each installation belongs to one owner and runs on that owner's own computer with that owner's WhatsApp linked device, model-provider credentials, local database, and runtime files.

The root README is the source of truth for the supported installation. The gateway and multi-user work described in MULTI_USER_ARCHITECTURE.md and GATEWAY_SETUP.md is experimental and is not part of the supported release.

## Implemented components

- Python conversation and policy package with contact approval, communication profiles, bounded conversation history, model-provider adapters, and guarded draft decisions.
- Local Python dashboard for authentication, contact/history review, profile approval, operating controls, and reply drafting.
- Node.js WhatsApp linked-device connector for QR pairing, local session storage, contact/chat/history sync, media download, and an authenticated loopback API.
- Guarded outbound transport. Message delivery is disabled by default and requires the global environment switch, an explicitly selected and approved private contact, the per-contact send setting, Automatic mode, the configured time window, and the daily distinct-contact limit.
- Automated Python tests, lint checks, connector type-checking, and GitHub Actions CI.

## Known limitations

- The WhatsApp connector is unofficial and may break or result in account restrictions. No ban-safe or risk-free guarantee is possible.
- WhatsApp controls history synchronisation; complete historical import is not guaranteed.
- Downloaded media is stored locally, but downloading media does not mean every image, video, document, or voice note is understood.
- Model output can be wrong or ungrounded. Review drafts and keep outbound delivery disabled while evaluating the system.
- CI does not prove a live WhatsApp pairing, hosted-model quality, or safe autonomous delivery.
- No multi-user tenant isolation, public dashboard deployment, production SLA, or production security certification is claimed.

## Roadmap

### 1. Stabilise the single-owner installation

- Validate the documented fresh install on clean Linux environments.
- Keep environment examples, package metadata, and setup instructions aligned with actual runtime behavior.
- Improve backup and restore guidance for local databases and linked-device sessions.
- Continue regression testing for authentication, connector API boundaries, and outbound safety gates.

### 2. Evaluate model behavior

- Maintain synthetic tests for grounding, tone, language, and no-response decisions.
- Test supported languages and model providers with synthetic or explicitly authorised test conversations.
- Record limitations rather than treating one successful model response as evidence of general reliability.

### 3. Multi-user phase (future, unsupported)

Before multi-user support can be announced, the project must complete:

- A documented threat model and independent security review.
- Verified per-account isolation for databases, media, WhatsApp auth, tokens, settings, and process environments.
- Cross-account negative tests for every data and action route.
- Real second-account WhatsApp pairing and end-to-end tests.
- Host-crash, restart, duplicate-process, backup, and restore tests.
- A reviewed invitation, account revocation, and recovery lifecycle.

Do not expose the gateway publicly or invite other accounts before these gates are complete.

## Development checks

From the repository root, activate the virtual environment and run: ruff check src tests, then pytest -q.

For the WhatsApp connector, run npm ci and npm run typecheck from the whatsapp-connector directory.

See CONTRIBUTING.md for contribution expectations and SECURITY.md for vulnerability reporting.
