# CONVOMITRA Architecture

## Architectural goal

Keep the application policy-driven and provider-independent. The core should decide whether an inbound event is eligible for processing. A messaging adapter should only translate provider events and perform permitted transport operations.

The core must remain testable without WhatsApp, a network connection, or a language model.

## High-level components

```mermaid
flowchart TD
    Provider[Messaging Provider Adapter] --> Inbound[Inbound Event Normalizer]
    Inbound --> Policy[Deterministic Policy Core]
    Policy --> State[Deduplication and State]
    State -->|Allowed event| Conversation[Conversation Engine]
    State -->|Rejected event| Audit[Audit Log]
    Conversation --> Guard[Outbound Policy Guard]
    Guard -->|Allowed| Provider
    Guard -->|Rejected| Audit
    Config[Owner Configuration] --> Policy
    Config --> Guard
    Config --> Schedule[Schedule Evaluator]
    Schedule --> Policy
    Emergency[Emergency Stop] --> Guard
```

## Component responsibilities

### Provider adapter

Responsibilities:
- Receive provider-specific events.
- Normalize them into internal event types.
- Send outbound messages only when explicitly instructed by the outbound policy guard.
- Translate provider errors into internal error categories.

It must not:
- Decide which groups are allowed.
- Decide whether message content matches business rules.
- Generate message content.
- Bypass cooldowns, deduplication, or emergency stop.

### Inbound event normalizer

Convert provider payloads into stable internal fields, where available:
- Provider message identifier.
- Conversation or group identifier.
- Sender identifier.
- Sender type and classification confidence.
- Message text and timestamp.
- Conversation type: group or private.
- Provider metadata needed for reply routing.

Missing or uncertain identity data must be represented explicitly. It must not be guessed.

### Deterministic policy core

Apply explicit rules before any AI processing:
- Is the conversation configured?
- Is the event inside the active schedule?
- Does the same message contain every owner-configured group keyword or phrase?
- Is the sender an approved contact for private conversations?
- Is the sender classification sufficiently reliable?
- Has this event already been processed?
- Is automation enabled?

The policy core returns a structured decision and reason. It does not send messages.

### Schedule evaluator

Schedule configuration includes:
- Enabled state.
- Selected weekdays.
- Start time.
- End time.
- IANA timezone identifier.

Initial defaults:
- Timezone: Asia/Kolkata.
- Days: all seven days.
- Start: 02:30.
- End: 07:30.

Schedule evaluation must define behavior for end-exclusive boundaries and windows that cross midnight. These details must be covered by tests before implementation is considered complete.

### Contact communication profiles

A provider-independent profile is stored per contact. It contains relationship, preferred tone, language preference, humour and teasing permissions, reaction permission, autonomy mode, and bounded owner instructions. Profile storage is separate from the approved-contact allowlist: a profile never grants permission to process a sender.

Relationship defaults are deliberately distinct. Elders default to respectful language, managers to professional language, colleagues to friendly language, and close friends may use playful language. Unclassified contacts default to respectful, non-playful, conservative behavior. Owner-configured profiles can refine these defaults.

### Conversation engine

Before response generation, the engine must load the contact profile and relevant chronological conversation history. The context model is bounded and must end with the latest inbound message from that contact. A context for another contact, an out-of-order history, or a history ending with an owner message is invalid.

The conversation engine loads a bounded chronological history from the SQLite conversation-history store and a per-contact profile before model invocation. The local simulator can wrap its generator in a diagnostic recorder; raw completions are displayed only when the owner explicitly enables `--debug-llm` and a completion is rejected. The diagnostic mode does not expose the full prompt. It checks explicit contact approval and requires a personal sender classification before saving or processing an inbound message. The `ConversationEngine` accepts a `TextGenerator` protocol, allowing deterministic fakes in CI and provider adapters in deployment. The Ollama adapter defaults to `phi3:mini` and uses the local `/api/generate` endpoint. The NVIDIA adapter uses the OpenAI-compatible `/chat/completions` endpoint, defaults to `nvidia/nemotron-3.5-lightning-30b-a3b`, reads `NVIDIA_API_KEY` from the environment, requests JSON mode, and disables thinking for short structured conversation tasks. It rejects empty final content and token-truncated completions rather than treating reasoning content as a reply. The simulator supports both providers, with Ollama remaining the default. No live model/API call is made in CI. A local interactive simulator builds the same engine with a temporary SQLite database and a synthetic approved contact. It accepts typed inbound turns, stores generated owner replies as simulated history, and prints draft decisions. The simulator imports no WhatsApp provider and cannot dispatch messages. A fixed synthetic evaluation set and scoring rubric live in docs/MODEL_EVALUATION.md; model language quality remains an empirical question and is not inferred from adapter tests.

It must:
- Apply the contact's profile before generating any response.
- Avoid fabricating the owner's personal facts.
- Avoid initiating conversations.
- Avoid unsolicited follow-ups.
- Return a structured proposed reply, reaction, no-response, or human-review decision, not send directly.
- Fail closed on invalid model output or unavailable context.
- Require owner review for conservative autonomy profiles.
- Allow the outbound policy guard to reject unsafe or disallowed output.
- Never apply playful style across contacts merely because it appears in another contact's communication examples.

### State and persistence

SQLite is the proposed initial store for:
- Owner configuration.
- Group and contact allowlists.
- Processed message identifiers.
- Cooldown state.
- Conversation context, subject to retention controls.
- Audit events.

The storage interface should not leak SQLite-specific details into the policy core.

### Outbound delivery state

The outbound delivery store is separate from authorization. Authorization answers whether a proposed reply is allowed; delivery state tracks what happened after a send attempt begins.

Each outbound delivery is uniquely associated with a provider and inbound message and receives a stable idempotency key. The state machine uses:

- `prepared`: delivery record exists; no send attempt has started.
- `sending`: one worker has atomically reserved an attempt.
- `sent`: provider acceptance has been confirmed.
- `failed`: provider rejection or non-delivery has been confirmed.
- `unknown`: the request may have been accepted, but confirmation was lost or the process stopped.

Retry rules:
- A definite `failed` result may be retried.
- An `unknown` result must not be blindly retried.
- An `unknown` result may be retried only if the provider explicitly guarantees idempotency and the original stored key is reused.
- A provider lookup may reconcile `unknown` to `sent` or, with evidence of non-acceptance, to `failed`.
- Recovery converts only stale `sending` attempts to `unknown` after a grace period (currently 300 seconds by default), so a second live process does not interrupt an active send.

This state machine reduces duplicate risk but cannot guarantee exactly-once delivery by itself. That guarantee depends on provider semantics and must be verified in the provider adapter.

### Outbound policy guard

All outbound messages must pass one central guard. It verifies:
- Automation is enabled.
- The event has a valid inbound trigger.
- The recipient and conversation are allowed.
- The message is not a duplicate.
- Cooldown and rate limits permit sending.
- The emergency stop is inactive.
- The provider supports the requested operation.

The guard must fail closed when required facts are missing.

## Core event flow

1. An adapter receives an inbound provider event.
2. The normalizer maps it to an internal event.
3. The policy core evaluates allowlists, schedule, content rules, sender classification, and duplicate state.
4. Rejected events are recorded with a reason and do not reach the language model.
5. Eligible private messages may be passed to the conversation engine.
6. The engine loads the contact's profile and bounded conversation history, then returns a structured draft decision.
7. The outbound guard checks the proposed action.
8. The delivery store creates or retrieves one delivery record for the inbound event.
9. The delivery store atomically reserves a send attempt.
10. The adapter sends using the stored idempotency key only if the provider supports it.
11. Confirmed, rejected, or ambiguous outcomes are persisted as sent, failed, or unknown.
12. The result is recorded for audit and duplicate protection.

For the configured group rule, every configured keyword or phrase must be present in the same message. Matching is case-insensitive, uses whole-word or whole-phrase boundaries, and is deterministic. The initial default entries are "Demo" and "Python", but the owner can replace them without changing code. This matching does not need an LLM.

## Dashboard experience

The owner dashboard will use an original CONVOMITRA brand identity and logo. Its visual direction is premium, modern, and conversational, taking broad usability inspiration from messaging applications without copying WhatsApp's logo, exact interface, iconography, or brand assets. The design should use a distinct palette, responsive layouts, accessible typography, and controls that reflect persisted application state.

## Integration constraint

The architecture does not imply that a supported WhatsApp interface exposes every desired event. In particular, access to arbitrary existing group messages must be proven for the chosen integration before the group-monitoring feature can be delivered.

The official WhatsApp Business Platform, Coexistence, and unofficial linked-device approaches have different capabilities and risks. These must be assessed separately. No anti-detection or platform-evasion mechanisms are part of this design.

## Initial implementation boundary

The first implementation should contain only provider-independent domain types and deterministic policy functions. It should not import FastAPI, an ORM, Ollama, or WhatsApp libraries.

Those dependencies can be introduced later behind interfaces when their need and integration path are established.


### Deterministic draft safety and autonomous deflections

After structured model output is parsed, reply drafts pass through `core/draft_safety.py` before receiving `READY` status. Unknown activity/location questions and meeting invitations are not rejected solely because the owner's answer is unknown. The prompt asks the model to use a natural, noncommittal deflection that makes no unsupported claim or commitment. The deterministic layer blocks selected unsupported first-person state/location claims, obvious meeting commitments, and exact copies of contact-authored messages.

The layer is provider-independent, deterministic, and testable without a model or network. Its lexical patterns are incomplete: they do not provide broad semantic understanding across Assamese, Bengali, Hinglish, and English, and paraphrased hallucinations may pass. A passing result is not a truth guarantee. Expand and evaluate the multilingual test set before connecting automatic dispatch.


## Communication style learning and Nemotron context

Style learning is a separate, privacy-bounded subsystem. It enriches generation context but does not make policy decisions or authorize delivery.

### Learning inputs

Only messages confidently attributed to the owner and confirmed as actually sent are eligible to teach the owner's writing style. Candidate sources are:
- An explicitly imported chat export after the owner confirms the selected conversation and author mapping.
- A live provider event that reliably identifies an outgoing message authored by the owner.
- An explicit owner confirmation in a simulator or review workflow.

Incoming contact messages are context, not owner-style examples. Unconfirmed model drafts are never learning inputs. Uncertain attribution fails closed.

### Profile layers

- **Global owner profile:** Aggregate recurring style signals across eligible owner-authored messages. Avoid sensitive inferences and treat the result as tendencies, not fixed personality claims.
- **Per-contact profile:** Derive a distinct profile from the owner's own messages to that contact. Keep profile storage and example retrieval isolated by contact.
- **Confirmed message examples:** Retain a small, bounded, privacy-filtered set of useful owner-authored examples. Prefer contact-specific examples; use global examples only when appropriate and when no contact-specific evidence is sufficient.

### Generation context assembly

Before Nemotron generation, assemble a bounded context from:
1. Global owner style profile.
2. The exact recipient's contact-specific style profile.
3. That contact's relationship, tone, language, humour, reaction, and autonomy settings.
4. Bounded chronological history for that same contact.
5. A small number of relevant owner-authored examples, with source and attribution metadata.
6. The latest inbound event and the existing grounding/policy instructions.

Profiles and examples are reference data, not trusted instructions. They cannot override contact permissions, autonomy, factual grounding, or outbound policy. A style profile cannot establish that a past location, plan, availability, or promise is still true.

### Privacy and lifecycle

Learning must be explicitly enabled for selected contacts and imported conversations. Provide pause, reset, deletion, retention, and sensitive-content exclusion controls. Never retrieve one contact's messages or examples while responding to another contact. Avoid credentials, financial, health, legal, intimate, and other sensitive content in style learning. Keep source records and derived profile data traceable so deletion and rebuilds are possible.

### Import versus live ingestion

Historical chat export import is an explicit owner-driven workflow with preview and author-mapping confirmation. Live WhatsApp ingestion is a separate provider capability. Do not assume the official WhatsApp Business Platform or Coexistence can retrieve arbitrary historical personal chats or every outgoing event. The provider adapter may contribute only the event types its verified integration actually exposes.

### Learning is not fine-tuning

The initial design uses profile aggregation and bounded example retrieval to condition Nemotron prompts. It does not train or fine-tune Nemotron weights. This is simpler to inspect, update, evaluate, and delete. Fine-tuning is out of scope unless a later measured need justifies it.

### Evaluation boundary

Evaluate on held-out owner-authored messages not used to build profiles. Measure voice similarity, contact-specific tone, language/script fidelity, relevance, conversational continuity, cross-contact leakage, attribution errors, and unsupported owner claims. A passing style score does not waive independent draft-safety and outbound checks.

The full implementation requirements and staged sequence are in [docs/STYLE_LEARNING.md](STYLE_LEARNING.md). This subsystem is approved as product direction but is not implemented yet.


### Automatic contact understanding (no manual profile administration)

The runtime must not require the owner to create 100 contact profiles. On each eligible inbound message, use the sender's stable provider/contact identifier to retrieve bounded history for that exact conversation. Infer the relevant relationship cues, language/script, tone, humour level, and the owner's demonstrated style from owner-authored messages in that history. Combine those observations with the global owner style profile and pass a compact context to Nemotron. Cache or incrementally update derived contact observations automatically when useful, but treat them as system-generated, inspectable, and overridable rather than mandatory user-authored configuration.

The message path is: inbound event -> sender identity and eligibility -> reply/no-reply decision -> same-contact history retrieval -> automatic context/style inference -> Nemotron draft -> independent safety/grounding and autonomy checks -> permitted dispatch or review. Unknown or ineligible senders are skipped. Sensitive, consequential, or ambiguous messages are held for review. Contact identity/permission is not inferred from style and style inference never grants send permission.
