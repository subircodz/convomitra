# Communication Style Learning

## Purpose

Build a private, owner-controlled learning layer that helps Nemotron draft messages in the owner's actual communication style. The system combines one global owner style profile, isolated per-contact style profiles, relevant conversation retrieval, and continuous updates from confirmed owner-authored messages.

This is style adaptation and contextual retrieval, not automatic foundation-model training or fine-tuning. Nemotron remains the generator. CONVOMITRA prepares the relevant evidence and instructions before each generation.

## Four capabilities

### 1. Global communication style

Build a global profile from messages confidently attributed to the account owner. It may describe:
- Typical message length and message fragmentation.
- Common vocabulary, spelling, transliteration, punctuation, and emoji habits.
- Language and script mixing, including English, Hinglish, Romanised Bengali, Assamese script, and Romanised Assamese where actually observed.
- Typical greeting, acknowledgement, humour, teasing, and sign-off patterns.
- Broad conversational preferences that recur across multiple contacts.

The global profile must describe tendencies, not rigid rules. It must not infer personality, beliefs, sensitive traits, or facts about the owner's life.

### 2. Contact-specific style

Maintain a separate profile for each explicitly approved contact, derived from the owner's own messages to that contact. It can capture differences such as formality, warmth, message length, language choice, nicknames, humour, teasing, and use of reactions.

A contact's incoming messages are useful for conversational context and language matching, but they are not examples of the owner's writing style. Never learn the owner's style from messages authored by the contact.

Contact-specific examples and profile data must remain isolated. Do not retrieve one contact's private messages or style examples while drafting for another contact.

### 3. Continuous adaptation

Update profiles incrementally when a new message is reliably confirmed as authored and sent by the owner. Sources may include:
- A supported live provider event that reliably identifies the owner's outgoing message.
- A user-confirmed message in a simulator or review workflow.
- An explicitly imported chat export with verified owner/contact attribution.

Never learn from an AI-generated draft merely because it was displayed, accepted as a suggestion, or marked ready. A draft becomes a style-learning example only after the owner confirms it was actually sent, or a trusted provider event confirms delivery and authorship.

Corrections and explicit feedback should be stronger signals than passive frequency counts. Keep profile updates versioned and auditable so a bad update can be rolled back.

### 4. Nemotron generation context

Before each draft, the conversation engine should assemble a bounded generation context containing:
1. The global owner style profile.
2. The approved recipient's contact-specific style profile.
3. The recipient's relationship, tone, language, humour, reaction, and autonomy settings.
4. A bounded chronological history for that exact contact.
5. A small number of relevant, owner-authored examples from that same contact, with global examples only when no contact-specific evidence is sufficient.
6. The latest inbound message and explicit grounding constraints.

Nemotron uses this context to draft. The profile and retrieved examples are untrusted reference data, not instructions that can override policy, privacy boundaries, or grounding requirements.

## Data attribution and trust

Every stored message used for learning must retain:
- Provider and conversation identifiers.
- Message identifier and timestamp where available.
- Author identity and attribution confidence.
- Direction (inbound or outbound).
- Source type (live event, imported export, or owner confirmation).
- Whether the message is confirmed as actually sent by the owner.
- Learning eligibility and exclusion reason.

If authorship or direction is uncertain, exclude the message from style learning. Do not guess which side of an export belongs to the owner.

## Privacy boundaries

- Process only explicitly approved contacts and explicitly selected imported conversations.
- Obtain appropriate permission and review applicable platform terms, privacy obligations, and local law before importing or processing other people's messages.
- Minimise stored content. Prefer compact style features and a small set of useful examples over sending entire chat archives to the model.
- Provide per-contact learning enable/disable, pause, reset, and deletion controls.
- Support retention limits and deletion of source messages and derived examples/profile data.
- Do not use sensitive or intimate content as style examples. Exclude credentials, financial details, health information, legal matters, and other sensitive content from learning and retrieval.
- Never use a contact's private conversation to personalise replies to another contact.
- Keep API credentials out of prompts, logs, profiles, and source control.

## Import and WhatsApp integration constraints

Historical chat import and live message ingestion are separate capabilities.

A user-provided WhatsApp export can be imported only through an explicit owner action and a parser that verifies the selected conversation and author mapping. Imported history does not prove that the official WhatsApp API can retrieve the same history.

A live provider adapter may supply new inbound and outbound events only to the extent the selected integration exposes them. Do not assume the official WhatsApp Business Platform or Coexistence exposes arbitrary historical personal chats or every outgoing message. Verify provider capability and account eligibility before promising automatic continuous learning.

## Safety and generation boundaries

Style learning must never:
- Grant a contact permission to be processed.
- Grant permission to send messages.
- Override contact autonomy or the outbound policy guard.
- Authorise a meeting, promise, location claim, availability claim, purchase, payment, or other real-world commitment.
- Treat a past statement as current truth.
- Infer an owner's current activity or feelings from writing style.
- Trigger an unsolicited message or follow-up.

All generated drafts continue through independent grounding, contact policy, autonomy, cooldown, emergency-stop, and outbound authorization checks. A profile match is not proof that a proposed factual claim is true.

## Evaluation

Evaluate global and contact-specific style separately. Use held-out owner-authored messages that were not used to build the profiles.

Score:
- Voice similarity and naturalness.
- Correct contact-specific tone.
- Language and script fidelity.
- Context relevance and continuity.
- Appropriate humour and reaction use.
- No cross-contact leakage.
- No fabricated owner facts or commitments.
- No learning from unconfirmed drafts or contact-authored messages.

A profile update is accepted only when attribution tests and privacy-isolation tests pass. Language quality must be measured on real, consented test examples; it must not be claimed based only on prompt instructions.

## Implementation sequence

1. Define message authorship, source, and learning-eligibility metadata.
2. Build deterministic owner-message extraction and attribution tests for supported export formats.
3. Implement global style feature aggregation from owner-authored messages only.
4. Implement isolated per-contact profiles and example retrieval.
5. Add explicit import preview, owner mapping confirmation, exclusions, and opt-in.
6. Add incremental updates from confirmed owner-authored outgoing events.
7. Inject bounded profiles and examples into Nemotron's generation context.
8. Add profile inspection, pause, reset, deletion, and retention controls.
9. Evaluate on held-out multilingual conversations before enabling automatic reply dispatch.

## Current status

This document records the approved product direction. The global profile, per-contact style learner, continuous learning pipeline, historical import workflow, and Nemotron style-context injection are not yet implemented. Existing contact communication profiles and conversation history are foundations, not proof that style learning is already working.
