# CONVOMITRA Development Plan

## Purpose

Build a self-hosted personal communication assistant in small, testable stages. The application must keep message policy separate from WhatsApp transport so that unsupported platform capabilities do not dictate the entire design.

This plan distinguishes intended behavior from implemented behavior. A stage is complete only when its acceptance criteria pass.

## Non-negotiable product rules

1. Monitor only groups explicitly configured by the owner.
2. Group matching uses owner-configured keywords or phrases. Every configured entry must occur in the same message, without case sensitivity. The initial defaults are "Demo" AND "Python".
3. Group monitoring has individually configurable days, start time, end time, timezone, and an enable or disable control.
4. The initial schedule defaults to every day from 02:30 to 07:30 in Asia/Kolkata.
5. A matching group message may trigger one relevant private reply to its sender. No unrelated promotional content.
6. Private-message automation is limited to contacts explicitly approved by the owner.
7. The personal assistant responds to incoming messages. It must not initiate conversations or send unsolicited follow-ups.
8. Unknown contacts, spam, unsolicited promotions, and uncertain sender classifications are skipped.
9. The assistant must not invent the owner's actions, location, availability, feelings, opinions, or commitments.
10. Duplicate processing, cooldowns, audit records, and a global emergency stop are required controls.
11. Do not implement techniques intended to evade platform anti-abuse systems.
12. Never describe an integration as ban-proof or risk-free.

## Delivery stages

### Stage 0: Repository and engineering foundation

Status: Complete

Deliverables:
- Python package layout.
- Development and test configuration.
- Architecture and implementation plan.
- Explicit separation between domain rules and external messaging providers.

Acceptance criteria:
- Repository layout is documented.
- No WhatsApp provider dependency is required by the core package.
- Automated tests can run without a WhatsApp account or network access.

### Stage 1: Deterministic policy core

Status: In progress

Deliverables:
- Message and sender domain types.
- Configurable group allowlist.
- Case-insensitive same-message matcher for configurable keywords and phrases, defaulting to Demo plus Python.
- Configurable weekly schedule and timezone handling.
- Explicit decision results such as accept, ignore, and reason.
- Unit tests for boundaries and edge cases.

Acceptance criteria:
- Messages containing only some configured keywords do not match.
- Keyword phrases such as "Gen AI" match as phrases and do not match partial words.
- The owner can change the configured keywords without changing application code.
- Terms split across separate messages do not match.
- Matching is case-insensitive.
- Unconfigured groups are always ignored.
- Disabled schedules and inactive days or times are ignored.
- Schedule boundaries and timezone behavior are tested.

### Stage 2: State, deduplication, and response controls

Status: In progress

Progress:
- SQLite-backed inbound message claims implemented and tested.
- Duplicate claims are rejected across repeated calls, store recreation, and concurrent workers.
- SQLite-backed approved-contact storage and fail-closed private-contact policy implemented and tested.
- Persistent per-contact and per-rule cooldown reservations implemented and tested.
- Metadata-only append audit log implemented and tested.
- Persistent global emergency stop implemented and tested, defaulting to active.
- Central outbound authorization guard implemented and tested. It re-evaluates the group/contact policy, checks claimed inbound state, atomically reserves cooldowns and one outbound authorization, and records the decision.
- Persistent outbound delivery state machine implemented and tested: prepared, sending, sent, failed, and unknown.
- A delivery is uniquely associated with its provider and inbound message, with a stable idempotency key.
- Ambiguous outcomes and interrupted send attempts are recovered as unknown and are not retried blindly.
- Definite provider rejection can be retried; unknown outcomes can be retried only when provider-side idempotency is explicitly supported and the original key is reused.
- Provider integration, provider-specific reconciliation, and wiring the delivery state machine into the actual send path remain outstanding.

Deliverables:
- Persistent message identity and processing state.
- Duplicate-message protection.
- Persistent approved-contact allowlist and private-contact eligibility policy.
- Atomic per-contact and per-rule cooldown controls.
- Central outbound reply authorization policy.
- One-time outbound authorization reservation per inbound event.
- Persistent outbound delivery records and conservative retry state machine.
- Metadata-only audit events.
- Global emergency stop, active by default and fail-closed if its state row is missing.

Acceptance criteria:
- Reprocessing the same message cannot send a second reply.
- Only explicitly approved personal contacts can pass private-message eligibility checks.
- Business accounts and uncertain sender classifications are rejected.
- A stopped system cannot send outbound messages.
- Every send decision has a recorded reason.
- A definite provider rejection can be retried after recording non-delivery.
- An ambiguous timeout or interrupted send is marked unknown and is never blindly retried.
- An unknown delivery may be retried only when provider idempotency is explicitly supported, using the same stored key.
- A provider-confirmed delivery can be reconciled from unknown to sent.
- The system does not claim exactly-once delivery without provider guarantees.

### Stage 3: Personal conversation engine

Status: Not started

Deliverables:
- Conversation context interface.
- Language and tone adaptation for English, Hinglish, and Romanised Bengali.
- Local model adapter, initially evaluating Ollama.
- Grounding rules that prevent fabricated personal facts.
- Conservative handling of uncertain intent.

Acceptance criteria:
- The assistant only responds to approved inbound private messages, using the Stage 2 contact policy.
- It does not initiate or schedule follow-up messages.
- It does not invent personal details.
- Unknown, promotional, and spam messages are skipped.
- Model output is subject to policy checks before any send operation.

### Stage 4: Storage and dashboard

Status: Not started

Dashboard design direction:
- Original CONVOMITRA logo and brand identity, with no WhatsApp logo or copied interface.
- Premium, modern, conversation-inspired layout.
- Distinct deep-ink, neutral, and green/teal visual palette.
- Responsive desktop and mobile layouts.
- Accessible typography, contrast, and clear owner controls.
- Dashboard settings must reflect persisted application state, never placeholder values.

Deliverables:
- SQLite persistence.
- Configuration management.
- Group and contact allowlist screens.
- Schedule controls.
- Activity and audit views.
- Emergency stop control.

Acceptance criteria:
- Settings survive application restarts.
- Secrets are not displayed or stored in source control.
- The owner can disable automation immediately.
- Dashboard state reflects actual application state.

### Stage 5: WhatsApp integration feasibility and adapter

Status: Not started

Deliverables:
- Written comparison of supported integration approaches.
- Verification of account eligibility and actual group/private-message capabilities.
- Provider adapter interface.
- Integration tests against a permitted test environment.
- Operational documentation covering limitations and account risks.

Acceptance criteria:
- No arbitrary existing-group access is assumed.
- Unsupported capabilities are reported clearly.
- No production rollout occurs until the selected integration is tested.
- No anti-detection or evasion behavior is included.

### Stage 6: End-to-end validation

Status: Not started

Deliverables:
- End-to-end tests for allowed and rejected message flows.
- Failure and restart tests.
- Rate-limit and duplicate tests.
- Privacy and security review.
- Setup and recovery documentation.

Acceptance criteria:
- The system fails closed when policy, sender identity, or provider state is uncertain.
- Every outbound message can be traced to an allowed rule and inbound event.
- Emergency stop is verified under active processing.

## Working method

- Implement one small stage at a time.
- Write tests before connecting external services.
- Keep provider-specific code outside the policy core.
- Update this plan and README.md whenever a development phase, feature scope, or project status changes.
- Never mark a feature complete based only on a successful mock or placeholder.
- Do not reuse Cupid's runtime or configuration.
