<p align="center">
  <img src="assets/brand/convomitra-mark.svg" alt="CONVOMITRA original brand mark" width="112">
</p>

<h1 align="center">CONVOMITRA</h1>

<p align="center"><strong>Your conversations. Your voice. Your AI.</strong></p>

CONVOMITRA is a planned self-hosted AI-powered personal communication assistant for WhatsApp. It is being designed to help a person manage selected conversations with configurable rules, contact controls, language-aware responses, and clear safeguards.

> **Project status:** Early development. An experimental QR-linked connector, local history importer, contact-isolated style-profile analyser, and loopback-only dashboard are now implemented on the history-learning feature branch. QR pairing and real WhatsApp history availability still require device testing. The dashboard does not send messages. Live drafting supports hosted NVIDIA Nemotron Ultra by default and optional local Ollama; outbound WhatsApp sending remains disabled. Feature descriptions below distinguish tested components from unverified end-to-end behavior.

## What is CONVOMITRA?

CONVOMITRA is a personal WhatsApp communication agent intended to work within user-defined boundaries. It combines configurable message monitoring with an AI-assisted response engine.

The project has two main goals:

1. **Configured group monitoring:** Check only the WhatsApp groups selected by the owner, during configured days and time windows, for messages that meet explicit matching rules.
2. **Approved-contact conversations:** Assist with incoming private conversations from contacts approved by the owner, using relevant conversation context and a language style suited to the exchange.

CONVOMITRA is not intended to be a bulk messaging tool, lead-generation bot, unsolicited outreach system, or mass group-monitoring service.

## Planned capabilities

### 1. Configurable group message rules

- Monitor only groups explicitly selected by the owner.
- Configure the required keywords or phrases without changing application code.
- Require every configured keyword or phrase to appear in the same message.
- Match without case sensitivity, using whole-word or whole-phrase boundaries.
- Start with Demo AND Python as the default rule.
- Allow the owner to change the rule, for example to Tomorrow AND Gen AI.
- Configure active days of the week.
- Configure a start time and end time.
- Use Asia/Kolkata as the initial default timezone.
- Enable or disable the monitoring schedule.
- Send a relevant private reply to the original sender when the configured rule matches.
- Prevent duplicate processing of the same message.
- Track outbound delivery states so timeouts and interrupted sends are not blindly retried.
- Reuse a stable provider idempotency key when the selected provider explicitly supports it.

The initial proposed schedule is daily from 2:30 AM to 7:30 AM IST. The schedule is intended to be configurable rather than hard-coded.

A group match is not permission to send unrelated promotions. Automated replies must remain relevant to the message that triggered them.

### 2. Premium owner dashboard

The planned dashboard will have an original, modern visual identity designed around the clarity and familiarity of a conversational messaging app, without copying WhatsApp branding or its exact interface.

Design direction:
- Original CONVOMITRA logo and visual language.
- Deep ink and warm neutral surfaces with a distinctive green/teal accent.
- Clear conversation-inspired navigation and message activity views.
- Focused controls for group selection, keyword rules, schedules, approved contacts, cooldowns, and emergency stop.
- Responsive layout for desktop and mobile.
- Accessible contrast, readable typography, and restrained motion.
- No WhatsApp logo, copied iconography, or misleading implication of Meta affiliation.

An initial working dashboard for connector status, explicit contact selection, history import, and style-profile review is implemented. The dashboard now also displays the live WhatsApp pairing QR and pairing state from the loopback-only connector API; the QR is cleared after connection or disconnection and refreshed when a new QR is issued. The broader dashboard controls remain planned.

### 3. Personal contact assistant

- Respond only to incoming private messages from contacts approved by the owner.
- Use conversation history where available and appropriate.
- Support English, Hinglish, Romanised Bengali, Assamese script, and Romanised Assamese as contact language preferences.
- Maintain a separate communication profile for each approved contact, including relationship, tone, humour, teasing, reactions, language, and autonomy.
- Read a bounded, chronological conversation history before preparing a response.
- Use respectful defaults for elders, professional defaults for managers, and playful defaults only for close friends when configured.
- Fall back to conservative, respectful behavior when a contact has no profile.
- Maintain context across a natural back-and-forth exchange.
- Ignore unknown contacts and messages identified as spam or unsolicited promotions.
- Avoid initiating conversations or sending follow-up messages when the other person has stopped replying.
- Avoid inventing the owner's activities, opinions, feelings, availability, or commitments.

### 4. Owner controls and accountability

Planned controls include:

- Contact and group allowlists.
- Configurable schedules and matching rules.
- Duplicate-message protection.
- Reply cooldowns and rate limits.
- Activity logs for received, ignored, matched, and replied-to messages.
- A global emergency stop.
- Persistent outbound delivery records with prepared, sending, sent, failed, and unknown states.
- Conservative recovery: an ambiguous timeout is not automatically retried unless provider-side idempotency is explicitly supported.
- Conservative handling when sender type or message intent cannot be identified reliably.

## WhatsApp integration and platform limitations

WhatsApp integration is a key technical constraint for this project.

The official WhatsApp Business Platform does not provide unrestricted access to arbitrary existing WhatsApp group conversations. Its Groups API has eligibility and group-creation restrictions, and it is not a general-purpose way to monitor groups that already exist in a user's WhatsApp account.

The WhatsApp Business App and the official Cloud API also have different capabilities. Coexistence eligibility and supported features depend on the account setup and provider. Group-message access must not be assumed to be available through Coexistence.

Unofficial WhatsApp Web or linked-device automation may introduce account, privacy, reliability, and terms-of-service risks. No integration can honestly be described as ban-proof or risk-free. CONVOMITRA will document integration limitations and will not implement techniques intended to evade platform anti-abuse systems.

**The QR-linked connector is experimental.** Pairing and available-history behavior must be tested on the owner's device. Group monitoring and autonomous personal replies are not enabled end to end.

## Dashboard design

The dashboard will have a premium, modern, conversation-inspired experience with an original CONVOMITRA identity. It will not use the WhatsApp logo or copy its exact interface. The first brand mark and detailed visual direction are available in the repository:

- [Dashboard design direction](docs/DASHBOARD_DESIGN.md)
- [Original CONVOMITRA brand mark](assets/brand/convomitra-mark.svg)

## Proposed technical architecture

The initial architecture is planned around separate components so that messaging integration can be changed without rewriting the conversation logic.

| Component | Proposed responsibility |
| --- | --- |
| Python | Core application logic |
| FastAPI | Local API and webhook endpoints |
| SQLite | Initial local storage for settings, contacts, message state, and audit records |
| Ollama | Optional local language model runtime |
| APScheduler | Configurable day and time scheduling |
| Web dashboard | Configuration, activity visibility, and emergency controls |
| Connector layer | Isolate WhatsApp integration from application rules |

These are proposed technologies. The final choices may change after integration feasibility and resource requirements are tested.

## Privacy and safety principles

CONVOMITRA is intended to be owner-controlled and conservative by default.

- Process only configured groups and approved contacts.
- Keep credentials and access tokens out of source control.
- Store only the data needed for configured functionality.
- Do not send unsolicited messages or bulk promotions.
- Do not fabricate personal information or commitments.
- Provide an emergency stop and an auditable activity history.
- Document platform restrictions and integration risks.
- Treat uncertain sender classification or message intent conservatively.

Before using the software with real conversations, the owner should review applicable WhatsApp terms, privacy obligations, local laws, and the permissions of everyone whose messages may be processed.

## Development status

This project is in active core development. Deterministic policy, persistence, outbound authorization, and delivery-state components are being built and tested independently of any WhatsApp provider.

| Area | Status |
| --- | --- |
| Project scope and requirements | Defined at a high level |
| WhatsApp integration | Under investigation |
| Group monitoring end to end | Planned; deterministic matching and schedule primitives implemented |
| Configurable schedule | Schedule evaluation implemented; persistent owner configuration and provider integration remain outstanding |
| Candidate contact allowlist | Implemented in the provider-independent core and exposed in the simulator CLI; only explicitly added candidates are eligible |
| Conversation drafting and contact-style evidence | Live inbound draft pipeline wired to NVIDIA Nemotron Ultra by default, with Ollama as an optional local provider; requires live device testing and model-quality evaluation |
| Contact communication profiles and bounded context models | Implemented and tested; history persistence and model prompt integration now implemented |
| Language generation and automatic language detection | Ollama and NVIDIA adapters plus simulator implemented; language quality, automatic detection, and code-switching validation pending. Repeatable synthetic evaluation protocol documented |
| Dashboard | Initial local dashboard implemented for connector status, live QR pairing, candidate selection, history import, and profile review; full configuration/activity UI remains planned |
| Audit logging and emergency stop | Implemented in the provider-independent core and tested |
| Outbound delivery state and conservative retry controls | Implemented in the provider-independent core and tested; not yet connected to a provider |
| Automated tests | Established; current CI checks run tests and Ruff |

Features will be marked complete only after implementation and testing. A planned feature should not be treated as available functionality. The current delivery state machine does not send messages and does not prove exactly-once delivery. Actual reconciliation and provider idempotency require a supported provider adapter.

## Try the conversation engine locally

You can test the real conversation engine without another person messaging you and without connecting WhatsApp.

1. Install the project and development tools from the repository root:

   ```bash
   python -m pip install -e ".[dev]"
   ```

2. Make sure Ollama is running and the model is available:

   ```bash
   ollama list
   ```

   The default model is `phi3:mini`. If it is not installed, run `ollama pull phi3:mini`.

3. Add the contacts you want to test as candidates. Use stable provider contact IDs; repeat the flag for multiple contacts:

   ```bash
   python -m convomitra.simulator --add-candidate friend-1 --add-candidate friend-2
   python -m convomitra.simulator --list-candidates
   ```

4. Import a WhatsApp text export for one candidate using the explicit author mapping below, or start with a fresh conversation:

   ```bash
   python -m convomitra.simulator --contact-id friend-1
   ```

   No manual relationship or tone profile is required. The model receives the relevant same-contact history and safe owner-authored style examples. Type `/exit` to stop.

Historical WhatsApp text exports can be imported for one candidate contact after you explicitly map the two author labels. Preview first, then repeat without `--dry-run` to confirm the import:

   ```bash
   python -m convomitra.import_whatsapp --file "/path/to/WhatsApp Chat.txt" --database ~/.local/share/convomitra/simulator.sqlite3 --contact-id friend-1 --owner-name "Your export name" --contact-name "Friend's export name" --dry-run
   ```

   Remove `--dry-run` to see the same counts and confirm before writing messages to the local database. The importer skips unknown author labels and never guesses which side is yours. The default date format is day/month/year; use `--date-format` if your export uses another order. Imported text remains local until a hosted model is used; sending prompts to NVIDIA means the relevant conversation context is processed by NVIDIA.

The simulator uses a persistent SQLite database at `~/.local/share/convomitra/simulator.sqlite3` by default. You can add candidate contact IDs, list them, and revoke them without creating manual communication profiles. For example:

   ```bash
   python -m convomitra.simulator --add-candidate friend-1 --add-candidate friend-2
   python -m convomitra.simulator --list-candidates
   python -m convomitra.simulator --contact-id friend-1
   ```

   Use `--database PATH` to choose another local database. The selected contact must already be on the candidate list. The simulator retains that contact's history across runs. It does not automatically add generated drafts to history: after a reply, you must confirm that you actually sent it before the simulator records it as an owner-authored message. Unconfirmed drafts are never treated as facts or style examples. Before each generation, the engine supplies a bounded set of safe owner-authored examples from that exact contact as style evidence; incoming messages are context only. **It never connects to WhatsApp and has no message-send capability.**

You can select another Ollama model with `--model MODEL_NAME`, change the local endpoint with `--base-url URL`, or adjust the request timeout with `--timeout SECONDS`.

For troubleshooting, add `--debug-llm`. When the engine rejects a model completion, the simulator prints the raw completion so you can inspect malformed JSON or missing fields. This option can display private conversation text; use it only in a private local session. It does not print the full prompt.

You can also select the hosted NVIDIA provider:

```bash
export NVIDIA_API_KEY="$(python -c 'import json,pathlib; print(json.loads((pathlib.Path.home()/".local/share/opencode/auth.json").read_text())["nvidia"]["key"])')"
python -m convomitra.simulator --provider nvidia
```

The example above reads the existing OpenCode NVIDIA credential into the current shell environment without printing it. It assumes the OpenCode credential file exists at the standard Linux path. Alternatively, set `NVIDIA_API_KEY` through your own secret manager. Never paste the key into source code, chat, or Git. NVIDIA receives the bounded conversation history and style examples supplied to the simulator, which may include imported personal chat text.

The NVIDIA adapter uses the OpenAI-compatible chat-completions endpoint and Nemotron Ultra's `reasoning_effort` control. Hosted Ultra does not advertise structured-output mode, so CONVOMITRA asks for JSON in the prompt and validates the returned object locally. Empty final content and token-truncated responses are rejected. NVIDIA Nemotron Ultra is the default live dashboard provider and requires a securely supplied `NVIDIA_API_KEY`. Switch back to local Ollama with `CONVOMITRA_LLM_PROVIDER=ollama`. When NVIDIA is selected, the bounded conversation history and owner-style examples are sent to NVIDIA's hosted service. Outbound WhatsApp sending remains disabled unless separately enabled in the connector, and this provider change does not enable it.

See [Model Evaluation](docs/MODEL_EVALUATION.md) for the fixed synthetic test set and scoring rubric. This validates the provider adapter and enables repeatable model comparison; it does not validate WhatsApp integration, actual delivery, or the quality of every supported language.

## Getting started

There is no production-ready WhatsApp installation or run procedure yet. The local simulator above is a development test tool, not a WhatsApp client.

For now, follow the repository for development updates and implementation notes.

## Frequently asked questions

### What is CONVOMITRA?

CONVOMITRA is a planned self-hosted AI-powered personal WhatsApp communication assistant. It is designed to apply owner-defined rules to selected group messages and assist with incoming conversations from approved contacts.

### Can CONVOMITRA monitor any WhatsApp group?

That is not currently established. The official WhatsApp Groups API has restrictions and does not provide general access to arbitrary existing groups. The supported integration must be determined before this feature can be promised.

### Can I configure the group keywords?

Yes. The default rule is Demo AND Python, but the owner can change it to phrases such as Tomorrow AND Gen AI. Every configured entry must appear in the same message. Matching is case-insensitive and does not match partial words. The configuration feature is being implemented.

### Can I choose which groups CONVOMITRA monitors?

The intended design is to monitor only groups explicitly configured by the owner. This feature is planned and is not yet implemented.

### Can I set specific days and hours?

Yes, configurable days, start time, end time, timezone, and an enable or disable control are part of the design. The scheduling feature is planned and is not yet implemented.

### Does CONVOMITRA reply to every WhatsApp message?

No. The intended design limits private replies to approved contacts and group replies to explicit matching rules. Unknown contacts, spam, unsolicited promotions, and messages outside configured rules should be ignored.

### What happens if a message send times out?

An ambiguous send result is recorded as unknown. CONVOMITRA does not blindly retry it because the provider may already have accepted the message. A retry is permitted only after confirmed non-delivery or when the provider explicitly supports idempotency and the same idempotency key is reused. Provider-specific reconciliation is not implemented yet.

### Does CONVOMITRA send follow-up messages automatically?

No. The intended personal assistant responds to incoming messages. It is not designed to initiate conversations or keep messaging someone after they stop replying.

### Which languages will CONVOMITRA support?

The planned language preferences are English, Hinglish, Romanised Bengali, Assamese script, and Romanised Assamese, with an Auto option. The current contact-profile model can store these preferences, but language detection, code-switching, and model-generated replies are not implemented yet.

### Is CONVOMITRA safe from WhatsApp bans?

No third-party automation approach can guarantee that an account will never be restricted or banned. Integration method, platform rules, message behavior, and account eligibility all matter. The project will document known risks rather than promise ban-free automation.

### Does CONVOMITRA use a cloud AI service?

The project includes an optional Ollama adapter and a local simulator that defaults to phi3:mini. The simulator can exercise the conversation engine without WhatsApp, but generated language quality still needs validation against the running local model.

## Dashboard design direction

The dashboard will use a new CONVOMITRA identity rather than copying WhatsApp. It will take inspiration from the ease of use of modern messaging products while using original components, a distinct color palette, custom logo artwork, and its own navigation system. The intended experience is premium, responsive, uncluttered, and practical on both a phone and a desktop.

Dashboard design is part of the product requirements. It is not yet a working UI.

## Project goals

CONVOMITRA aims to make personal communication assistance configurable, understandable, privacy-conscious, and controlled by the account owner. The priority is reliable behavior and clear boundaries, not sending the highest possible number of messages.

## Search and discovery

Topics related to this project include:

- CONVOMITRA personal WhatsApp assistant
- Self-hosted WhatsApp AI assistant
- AI-powered personal communication agent
- WhatsApp message automation with configurable rules
- WhatsApp group message monitoring limitations
- Local AI assistant with Ollama
- Python FastAPI WhatsApp integration
- Contact-based conversational assistant
- Multilingual AI messaging assistant

---

**Repository:** https://github.com/subircodz/convomitra

**Project name:** CONVOMITRA  
**Project category:** Personal AI communication assistant  
**Primary focus:** Configurable WhatsApp communication assistance  
**Development stage:** Early development


### Deterministic draft safety and autonomous deflections

Generated replies pass through a provider-independent deterministic check. Unknown activity, location, availability, and meeting questions are not automatically escalated just because the owner-specific answer is unknown. The model is instructed to keep the conversation moving with a natural, noncommittal deflection. The check rejects selected unsupported first-person state/location claims, obvious meeting commitments without owner authorisation, and exact repetitions of contact-authored messages.

This enables autonomous handling of routine uncertainty without inventing facts or accepting commitments. The lexical checks cover only selected phrasings and are not a multilingual semantic guarantee. Paraphrased hallucinations may still pass. No WhatsApp dispatch is implemented yet.


## Communication style learning

The approved direction is to give Nemotron a grounded, continuously improving picture of the owner's communication style through four connected capabilities:

1. **Global owner style:** A general profile of the owner's message length, vocabulary, spelling/transliteration, language mixing, punctuation, emoji habits, and recurring conversational patterns.
2. **Contact-specific style:** A separate profile for how the owner communicates with each approved contact, including formality, warmth, language, humour, teasing, and nicknames.
3. **Continuous adaptation:** Profiles update from reliably attributed, actually sent owner messages. Unconfirmed AI drafts are never treated as the owner's writing.
4. **Nemotron context:** Before drafting, Nemotron receives the global profile, the relevant contact profile, that contact's bounded conversation history, and a small set of relevant owner-authored examples.

This is profile learning and retrieval, not automatic model fine-tuning. Incoming contact messages provide context but are not examples of the owner's writing. Contact data and examples must never leak across conversations. Learning is separate from contact approval and message-send authorization.

Historical chat import and live WhatsApp ingestion are separate capabilities. An explicit chat export can be imported only after the owner confirms the conversation and author mapping. A live provider can contribute only the events it actually exposes; arbitrary historical WhatsApp access must not be assumed. The learning system will include opt-in, per-contact pause/reset/delete controls, retention limits, sensitive-content exclusions, and attribution checks.

See [Communication Style Learning](docs/STYLE_LEARNING.md) for the detailed design and evaluation criteria. **This learning pipeline is approved but not implemented yet.**


### Simplified operating model: automatic, not 100 manual profiles

The owner does **not** manually create or maintain a profile for every contact. Contact-specific style is inferred automatically from the relevant conversation history when a candidate message arrives. A global style profile captures recurring owner-wide habits; per-contact observations are derived on demand or maintained automatically from reliably attributed owner-authored messages. Nemotron receives only the compact, relevant context for the current sender. The user should not have to curate 100 profiles. Contact identity and eligibility are resolved by the contact/permission layer; style inference is a separate step. See [the style-learning specification](docs/STYLE_LEARNING.md).


## Experimental QR-linked WhatsApp connector

An experimental Node.js sidecar now explores the QR-linked-device method used by Periskope. It requests available history sync, stores contacts/chats/messages locally, and exposes a local authenticated API for contact selection and conversation retrieval. The connector uses the published @periskope/baileys package.

This is an unofficial WhatsApp Web-compatible integration, not the official WhatsApp Business Platform. It is not ban-safe, and full history availability is not guaranteed. The connector is now exposed in the first local dashboard for candidate selection and history import. Imported history is stored in the Python conversation database, but the live connector event stream is not yet wired into the conversation engine and autonomous sending is not enabled. See [WhatsApp Linked-Device Connector Investigation](docs/WHATSAPP_LINKED_DEVICE.md) and [the connector README](whatsapp-connector/README.md).

To try the isolated connector, use Node.js 20+, then run npm install, npm run typecheck and npm start from whatsapp-connector/. Scan the QR using WhatsApp > Linked Devices. Start with a secondary/test account.


## Overnight personal conversations and media

The intended personal-conversation mode is deliberately small: an owner may select a larger candidate list, while the connector enforces a hard maximum of five distinct contacts per local day during the configured overnight window. The initial connector defaults to 02:30–07:30 Asia/Kolkata; the limit can be lowered but not raised above five.

Media and voice notes are a required part of conversation understanding. The experimental connector now captures metadata for image, video, audio, document and sticker messages and downloads new media from selected private contacts into local storage with a seven-day default retention period. This is only the transport/storage layer. An opt-in Python processor now supports image description/OCR, voice transcription through a separately deployed speech endpoint, MP4 frame/audio extraction and PDF text/scanned-page processing. Cloud media is disabled by default. The processor is not yet wired end-to-end to connector message events or automatic replies; see [Media and Voice Understanding](docs/MEDIA_UNDERSTANDING.md).


## Environment configuration

CONVOMITRA loads environment settings from a project-root `.env` file when the Python dashboard or simulator starts. Copy `.env.example` to `.env` and add your own credentials. The real `.env` file is ignored by Git; never commit secrets. Existing shell environment variables take precedence over values in `.env`.

For the hosted NVIDIA provider, set `NVIDIA_API_KEY`. The dashboard defaults to NVIDIA Nemotron Ultra. To use local Ollama instead, set `CONVOMITRA_LLM_PROVIDER=ollama`. Missing NVIDIA credentials cause generation to fail clearly; they do not trigger a silent provider fallback.

## Local history-learning dashboard

The first dashboard slice is available on the feature/history-learning-dashboard branch. It provides a responsive local UI to:
- view connector connection and overnight-limit status;
- inspect synced contacts and explicitly select or revoke candidates;
- import available history only for enabled private-contact candidates;
- deduplicate repeated imports while preserving sender direction and timestamps;
- inspect contact-isolated writing-style observations based only on your sent messages;
- save owner-reviewed relationship, tone, and language overrides.

Install and start from the repository root:

    python -m pip install -e ".[dev]"

In terminal 1, start the experimental connector:

    cd whatsapp-connector
    npm install
    npm run typecheck
    npm start

After pairing WhatsApp while you are available, return to the repository root in terminal 2 and start the dashboard:

    python -m convomitra.dashboard

Open http://127.0.0.1:8780. The dashboard binds only to 127.0.0.1 and reads the connector API token from its local ignored .data folder. Do not expose this dashboard port to the internet or a public network.

The default Python application database is ~/.local/share/convomitra/convomitra.sqlite3. Set CONVOMITRA_APP_DB if you want to use a different database. See docs/HISTORY_IMPORT_AND_STYLE_REVIEW.md for the data flow, environment variables, and limitations.

**Important:** WhatsApp history sync is best-effort. The dashboard can import only what the connector actually stored. The importer does not recover unavailable history or historical media. Language observations are heuristics; ambiguous Bengali/Assamese script is labelled as ambiguous rather than guessed. The dashboard does not send messages, and owner-reviewed relationship, tone, and language overrides are synchronized into the live conversation engine before drafting.
