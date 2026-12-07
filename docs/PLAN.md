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

Status: In progress

Progress:
- Per-contact communication profiles implemented with relationship, tone, language preference, humour, teasing, reactions, autonomy, and bounded owner instructions.
- Relationship defaults distinguish elders, managers, colleagues, friends, close friends, family, and unclassified contacts.
- Missing profiles default to respectful, non-playful, conservative behavior.
- Bounded chronological conversation-context models implemented. Context must end with an inbound message from the relevant contact.
- Profile persistence is separate from contact approval. Saving a profile never approves a sender.
- SQLite conversation history implemented, isolated by provider and contact, with duplicate event protection and bounded chronological reads.
- Conversation engine implemented: it checks explicit candidate approval and sender classification, loads the contact profile and recent history, extracts bounded style examples only from owner-authored messages in that same contact history, and then asks the model for a structured reply/reaction/no-response/review decision. Incoming messages are never style examples.
- Candidate allowlist can be managed from the simulator CLI without creating manual per-contact communication profiles.
- Simulator now uses persistent SQLite history by default, so owner-confirmed replies and later inbound turns remain available across runs. A selected test contact must first be added to the candidate list.\n- Added an explicit WhatsApp text-export importer: the owner supplies exact owner/contact author labels, reviews a dry-run count, and confirms before local import. Unknown author labels are skipped rather than guessed.\n- Style evidence is selected from owner-authored messages across the stored contact history, separately from the bounded recent conversation window.
- Prompt policy applies relationship tone, language preference, humour and teasing permissions, grounding rules, and human-review guidance. Explicit rules prohibit unsupported owner facts and accepting or scheduling meeting commitments without an owner decision.
- Ollama adapter implemented using the Python standard library, defaulting to phi3:mini. No network/model calls run in CI.
- NVIDIA Nemotron adapter implemented using the Python standard library and NVIDIA's OpenAI-compatible chat-completions API. It defaults to Nemotron 3.5 Lightning, requires NVIDIA_API_KEY from the environment, requests JSON mode, disables thinking for short conversation tasks, and rejects missing or token-truncated final content. No live API calls run in CI.
- Local simulator supports explicit Ollama and NVIDIA provider selection; Ollama remains the default local fallback. It now persists history between runs and supports add/list/remove candidate-contact operations.
- A repeatable synthetic model-evaluation set and scoring rubric are documented in docs/MODEL_EVALUATION.md. Live model quality is not yet validated across all target languages.
- Interactive local conversation simulator implemented for Ollama and NVIDIA. It uses a persistent local database and an explicitly approved candidate contact. Proposed replies enter history only after explicit owner confirmation that the draft was actually sent. It has no WhatsApp connection or send operation.
- Simulator diagnostic mode implemented with `--debug-llm`; on a rejected completion it can display the raw model output for inspection. Diagnostics are opt-in because completions may contain private conversation text.
- Drafting is separate from sending. The engine exposes no WhatsApp send operation; conservative profiles require owner review.

Deliverables:
- Connect the history store to an actual permitted inbound provider once integration feasibility is established.
- Language and tone adaptation for English, Hinglish, Romanised Bengali, Assamese script, and Romanised Assamese, with an Auto preference. The current simulator does not yet expose a language selector.
- Validate Ollama generation against the owner's local phi3:mini runtime and tune prompt/output reliability.
- Run the synthetic evaluation set against Ollama and NVIDIA Nemotron; record language, relevance, voice, grounding, decision, and output-validity scores.
- Exercise synthetic elder, manager, friend, and close-friend conversations through the local simulator, then assess language quality and grounding.
- Grounding rules that prevent fabricated personal facts.
- Conservative handling of uncertain intent and sensitive exchanges.
- Separate decisions for text reply, reaction, no response, and human review.

Acceptance criteria:
- The assistant only responds to approved inbound private messages, using the Stage 2 contact policy.
- The relevant stored conversation history is loaded before response generation and ends with the latest inbound message.
- Unapproved contacts and business/unknown sender classifications never reach the model.
- The engine returns a structured draft decision and has no direct send capability.
- Invalid model output fails closed.
- Conservative autonomy requires owner review.
- Contact-specific relationship and tone settings are applied before generation.
- Elders and managers receive respectful or professional defaults, without automatic teasing.
- An unconfigured contact receives conservative, respectful defaults.
- A saved communication profile does not grant contact approval.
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


Safety progress:
- Added provider-independent post-generation checks.
- Unknown owner-state questions and meeting invitations can receive safe, noncommittal replies instead of being automatically escalated.
- Selected unsupported first-person state/location claims, obvious unauthorised meeting commitments, and exact repetitions of contact-authored messages are routed to review.
- This is an initial lexical safeguard, not complete semantic or multilingual fact verification. Paraphrased hallucinations may still pass.
- WhatsApp dispatch is not implemented. Autonomous send behaviour must be evaluated against a multilingual test set before provider integration.


## Stage 3 extension: Communication style learning

Status: Approved direction; not implemented

The owner has selected all four learning capabilities:

1. A global style profile derived only from confidently attributed owner-authored messages.
2. Separate per-contact style profiles derived from the owner's messages to each approved contact.
3. Continuous profile updates from messages confirmed as actually sent by the owner.
4. Bounded injection of the relevant global profile, contact profile, conversation history, and owner-authored examples into Nemotron's generation context.

Implementation requirements:
- Preserve author attribution, direction, source, and confirmation metadata for every candidate learning example.
- Incoming contact messages may inform context and language matching but must never be learned as the owner's writing style.
- Displayed or unconfirmed AI drafts must never enter the learning corpus.
- Isolate per-contact profiles and retrieved examples; no cross-contact retrieval.
- Keep style learning separate from contact approval, autonomy, outbound authorization, and factual grounding.
- Add explicit import preview and owner confirmation of author mapping for historical chat exports.
- Treat historical export import and live provider ingestion as separate sources. Do not assume WhatsApp APIs expose arbitrary historical chats or every outgoing event.
- Provide per-contact learning opt-in, pause, reset, deletion, retention controls, and sensitive-content exclusions.
- Use profiles as bounded reference context for Nemotron; this is not model fine-tuning.
- Evaluate on held-out owner-authored examples and test attribution, privacy isolation, voice, language, context, and hallucination rates.

Detailed specification and staged implementation sequence: [docs/STYLE_LEARNING.md](STYLE_LEARNING.md).

This extension must be implemented and evaluated before claiming that CONVOMITRA has learned the owner's style or enabling automatic reply dispatch based on learned profiles.


### Product workflow clarification: zero manual profile setup

The intended user experience is message-driven. When a message arrives, CONVOMITRA identifies the sender, checks whether the sender and message are eligible for automation, retrieves that sender's conversation history, infers relationship/tone/language and the owner's style in that conversation, and supplies compact relevant context to Nemotron. A global style profile may supplement this context. Per-contact style profiles/examples are generated and maintained automatically; the owner must not have to manually configure one profile per contact. Profile inspection and overrides are optional controls, not onboarding requirements.

Implementation must prioritise this automatic path over building a manual profile-management workflow. Keep explicit contact eligibility and safety controls separate from style profiling.


### Stage 3 implementation increment: candidate contacts and automatic style evidence

Status: Implemented in feature branch; pending automated CI verification

- The existing SQLite contact allowlist is the candidate list. Candidate IDs can be added, listed, and revoked from the simulator CLI. Adding a candidate does not require a manual relationship/tone profile.
- Before generation, the engine selects a small bounded set of safe owner-authored messages from that exact contact's history and includes them as style evidence for Nemotron.
- Incoming messages are excluded from owner-style examples. The evidence is used to imitate writing patterns, not to copy factual claims or establish the owner's current state.
- The simulator now keeps its SQLite history across runs. Only owner-confirmed sent drafts are recorded as owner-authored examples.
- This is prompt-time contact-specific style evidence, not a persistent learned profile, model fine-tuning, global style model, or live WhatsApp integration. The explicit historical text-export importer is implemented, but more export variants and attribution edge cases still need validation.
