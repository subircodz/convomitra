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

For live WhatsApp events, the context snapshot must never include messages later than the inbound event being answered. Brief message bursts from one contact are coalesced, and drafts for that contact are serialized so separate model calls cannot race against changing history. Logs must retain the triggering message identifier and text for diagnosis.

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

This document records the approved product direction. The current implementation imports selected private-contact history on each live inbound event, refreshes a persistent per-contact style observation from owner-authored messages, injects that learned observation plus recent owner-authored examples into the next Nemotron prompt, and analyses the latest 60 messages for conversational continuity. Recent owner messages (last 30 eligible examples) drive the current style estimate while the lifetime sample count is retained. This is continuous context/profile adaptation, not foundation-model fine-tuning.

Relationship labels are treated as starting context rather than immutable truth. The generation prompt asks the model to reassess the relationship from newer chronological evidence, distinguish a one-sided proposal from mutual acceptance, and avoid assuming marriage or commitment without clear confirmation. This is prompt-time contextual inference, not yet a separately persisted relationship-milestone memory. If a major relationship transition is older than the bounded conversation context, the agent may need a dedicated long-term milestone summary in a later increment.

Emoji-only text messages are valid inbound messages. WhatsApp reaction events are retained as contextual events and should not create a persistent stop state. A `no_response` decision applies only to the current message; later messages are processed normally.


## Simplified user experience: no manual contact profiles

The owner should not need to create, fill in, or maintain a profile for every saved contact. The system automatically infers contact-specific communication patterns from the relevant conversation history at reply time, optionally caching compact observations for efficiency. A global owner style profile captures recurring habits across eligible owner-authored messages; the current contact's own history supplies the relationship-specific nuance.

### Intended inbound-message pipeline

1. **Receive and identify:** Resolve the sender using a stable provider/contact identifier. Determine whether it is an individual, group, business, or unknown sender.
2. **Eligibility and intent:** Apply explicit contact permissions, sender classification, duplicate protection, and message-level rules. Decide whether to ignore, reply, react, or request human review.
3. **Retrieve history:** Fetch a bounded chronological history for this exact sender only.
4. **Infer context automatically:** Identify likely relationship cues, conversational tone, language and script, code-switching, humour/teasing norms, and the owner's demonstrated style in this conversation. Do not require a manually authored contact profile.
5. **Assemble generation context:** Combine the global owner style summary, the automatically inferred contact-specific observations, relevant owner-authored examples from this same conversation, and recent history. Keep it compact and bounded.
6. **Generate with Nemotron:** Ask Nemotron to produce a natural, context-aware response or a no-response/review decision in the required structured format.
7. **Independent checks:** Validate grounding, contact policy, autonomy, privacy isolation, duplicate/cooldown rules, and outbound safety. Style inference cannot authorize a reply or establish current facts.
8. **Dispatch or hold:** Send only when the sender is eligible and all checks pass; otherwise skip or hold for review.

### What is automatic and what remains configurable

- Automatic: global style aggregation, per-conversation style inference, language/script and tone detection, history retrieval, and compact Nemotron context assembly.
- Configurable: which contacts may be handled automatically, relationship/tone overrides when inference is wrong, allowed autonomy/reactions, exclusions, and learning pause/reset/delete controls.
- Optional: inspect or edit inferred contact observations. This is an override facility, not a setup task.

A saved phone contact can help identify a sender, but being saved in the address book should not silently grant permission to send messages. The owner must explicitly define the automation eligibility policy (for example, approve selected contacts or deliberately enable all saved personal contacts). Unknown, ambiguous, business, or otherwise ineligible senders fail closed.

### Learning and trust boundaries

Only reliably attributed, actually sent owner messages can teach the owner's style. Incoming contact messages supply context, not owner-style examples. Displayed or unconfirmed AI drafts are never learning inputs. Per-contact history and examples must never leak into another contact's generation context. Historical exports require an explicit import and confirmed author mapping; live WhatsApp event access is limited to the verified provider capabilities. This system uses profile aggregation and retrieval, not automatic model fine-tuning.


## Implementation checkpoint: contact candidates and prompt-time style evidence

The first implementation increment adds a persistent candidate allowlist and automatic style evidence to the existing conversation engine:

- A candidate is an explicitly enabled sender ID in the SQLite approved-contact store. Candidates can be added, listed, or revoked through the local simulator CLI. No manual relationship/tone profile is required to add one.
- The engine selects up to five safe owner-authored examples from the stored history for that exact contact (separately from the latest-message context window) and supplies them to Nemotron as writing-style evidence.
- Incoming messages are excluded from the style examples. The examples are contact-scoped and are not reused for another sender.
- The simulator database now persists between runs. Only drafts that the owner confirms were actually sent are stored as owner-authored messages and can become future style examples.

Limitations at this checkpoint:
- The importer currently targets WhatsApp Android text-export lines with day/month/year dates and exact two-person author labels. Other export formats, locale variations, and unusual system-message cases need more tests.
- The current implementation does not create a persistent learned profile or a global owner profile; it infers style from bounded examples at each generation.
- Live WhatsApp history ingestion and outgoing-message confirmation are not connected.
- Sensitive-content filtering is currently a conservative lexical screen, not a comprehensive privacy classifier.
- The deterministic post-generation guard remains incomplete for semantic and multilingual hallucinations.

Do not describe this checkpoint as completed style learning or enable real auto-send on its basis alone.
