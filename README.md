# CONVOMITRA

<p align="center">
  <img src="assets/brand/convomitra-mark.svg" alt="CONVOMITRA personal AI communication assistant logo" width="112">
</p>

<h1 align="center">CONVOMITRA</h1>

<p align="center"><strong>Your conversations. Your voice. Your AI.</strong></p>

**CONVOMITRA is an experimental, self-hosted AI-powered WhatsApp personal communication assistant built with Python and a Node.js linked-device connector.** It combines contact approval, conversation-history context, owner-reviewed communication profiles, multilingual reply drafting, configurable operating modes, and guarded message delivery.

The goal is not to send more messages. It is to help an owner handle selected conversations in a way that respects context, personal communication style, privacy, and explicit boundaries.

> **Current status:** Early development and device-level experimentation. The local dashboard, QR-linked WhatsApp connector, history import, contact review, profile synchronization, and live AI draft pipeline are implemented on the `feature/history-learning-dashboard` branch. The connector has a guarded send endpoint, but live outbound delivery is disabled unless separate environment and recipient-specific checks are satisfied. Group auto-replies are not enabled. This is not a production-ready or officially Meta-supported WhatsApp integration.

## At a glance

- **Project:** CONVOMITRA
- **Category:** Self-hosted AI communication assistant
- **Primary use case:** Context-aware replies for selected WhatsApp conversations
- **Core technologies:** Python, Node.js, SQLite, Ollama, NVIDIA Nemotron
- **AI providers:** NVIDIA-hosted Nemotron by default; optional local Ollama
- **Interface:** Local web dashboard bound to `127.0.0.1`
- **Messaging integration:** Experimental WhatsApp Web-compatible linked-device connector
- **Default delivery posture:** Outbound dispatch disabled
- **Repository:** [github.com/subircodz/convomitra](https://github.com/subircodz/convomitra)

## What problem does CONVOMITRA solve?

Keeping up with personal messages takes time. Generic chatbots can also miss the relationship, previous conversation, language, and tone that make a reply sound appropriate.

CONVOMITRA explores a different approach: an AI assistant that uses the relevant conversation history and an owner-reviewed communication profile before preparing a reply. It separates three decisions that should not be confused:

1. **Who is this contact?** Contact identity and approval are explicit.
2. **How should the conversation sound?** Relationship, tone, and language preferences can be reviewed by the owner.
3. **May a message be sent?** Message delivery has separate operating-mode, recipient, schedule, and authorization checks.

A playful writing style is not treated as proof that someone is a close friend. A generated draft is not automatically permission to send it.

## Current features

### 1. WhatsApp linked-device connector

The experimental Node.js sidecar uses the published `@periskope/baileys` package to explore a QR-linked WhatsApp Web-compatible session.

Implemented capabilities include:

- QR pairing through WhatsApp Linked Devices.
- Persistent linked-device credentials.
- Local SQLite storage for synced contacts, chats, and message events.
- Best-effort WhatsApp history synchronization.
- Explicit selection and revocation of private-contact candidates.
- An authenticated local API for connector data and operations.
- Metadata capture and local download of supported new incoming media from selected private contacts.

WhatsApp controls which history is made available. Requesting history synchronization does not guarantee that every historical message will be received. Historical media is not automatically backfilled.

This is an unofficial integration. It can break when WhatsApp changes its protocol and may expose the account to restrictions. It is not ban-safe, risk-free, or endorsed by Meta.

### 2. Local owner dashboard

The dashboard runs locally at `http://127.0.0.1:8780` and currently supports:

- Connector connection and pairing status.
- Synced-contact visibility and candidate selection.
- History import for selected private contacts.
- Contact-isolated writing-style observations based on owner-authored messages.
- Owner review of relationship, tone, and language settings.
- Connector operating-mode and status visibility.

The dashboard is intentionally bound to loopback. Do not expose its port or the connector API to the internet or a public network.

### 3. Context-aware AI reply drafting

For an eligible incoming private message, the Python pipeline:

1. Checks that the sender is a selected private-contact candidate.
2. Checks that the contact has an approved owner-reviewed profile.
3. Synchronizes available selected-contact history.
4. Applies the reviewed relationship, tone, and language settings.
5. Builds a conversation engine using the configured language-model provider.
6. Produces a guarded reply draft using relevant context and same-contact owner-authored style examples.

Live incoming bursts are briefly coalesced per contact before generation, then processed sequentially. The history snapshot is bounded by the triggering message timestamp, so messages that arrived later cannot leak into an earlier reply's context. Draft logs identify the exact inbound message and text that triggered generation.

The current reviewed profile interface exposes relationship, tone, and language overrides. Humour, teasing, reactions, and autonomy are derived from the selected relationship defaults; they are not currently independent dashboard controls.

Style learning is prompt-time context retrieval. It is **not** automatic model fine-tuning. Unconfirmed AI drafts must not be treated as examples of the owner's actual writing.

### 4. Contact-specific communication profiles

The design distinguishes observed writing patterns from relationship facts.

The system can analyse signals such as:

- Language and script patterns.
- Romanised language and code-switching.
- Message length and punctuation.
- Emoji frequency.
- Writing-style tone signals.

These observations are not relationship labels. The owner must confirm relationship information when it matters. Approved profile settings are synchronized into the live conversation engine before drafting.

### 5. Guarded outbound delivery

Message generation and message delivery are separate operations.

Outbound delivery uses two separate permissions: a global master switch and an explicit per-contact switch. Reviewing a communication profile does not enable sending.

For a contact to receive an automatic reply, all of the following must be true:

- `CONVOMITRA_ENABLE_OUTBOUND_DISPATCH=true` in the connector environment.
- The contact is selected as a private-contact candidate.
- The contact's profile has been reviewed and approved.
- **Enable automatic replies for this contact** is switched on in that contact's reviewed profile card.
- The connector operating mode is `automatic`.
- The configured active reply window is open.
- The WhatsApp session is connected and the connector's final authorization checks pass.

Disabling the per-contact switch blocks delivery for that contact. Removing a contact from the candidate list also disables its per-contact switch. Revoking profile approval disables automatic replies. Group and broadcast sending remains blocked.

**Outbound dispatch is disabled by default.** Setting the dashboard to Automatic or enabling an individual contact switch does not override the global environment switch. The connector's health endpoint reports the effective `outboundDispatchEnabled` state. If it reports `false`, generated replies remain drafts.

Manual mode is a global immediate stop. Switching to Automatic makes eligible contacts available for automatic replies again; sending still requires every other safety gate. Do not enable outbound delivery until recipient restrictions, active hours, contact approval, and the risks of unofficial WhatsApp automation are understood. Use a secondary/test account for experiments.

## Continuous conversation learning

For selected private contacts, each live inbound message triggers a refresh from the connector's stored conversation history. CONVOMITRA updates a persistent style observation from the owner's sent messages, weights the most recent 30 eligible owner messages for current style, and supplies that observation plus recent owner-authored examples to the model. The generation context includes up to 60 recent messages for continuity.

Emoji-only text and WhatsApp reaction events are treated as conversation context, not as a permanent stop signal. A no-response decision applies only to that one event; later messages are still processed.

Saved relationship labels are starting points, not permanent truths. The model is instructed to reassess newer conversation evidence, distinguish a one-sided proposal from mutual acceptance, and avoid assuming partner, engagement, or spouse status without clear confirmation. This is ongoing context/profile adaptation, not automatic foundation-model fine-tuning. A separate long-term relationship-milestone memory is not implemented yet, so very old transitions outside the recent context may not be retained reliably.

## How CONVOMITRA works

```text
Incoming private WhatsApp message
              |
              v
     Connector receives event
              |
              v
 Candidate contact selected?
              |
        yes   |   no -> Ignore
              v
 Owner-reviewed profile approved?
              |
        yes   |   no -> Skip
              v
 Sync available conversation history
              |
              v
 Apply contact-specific profile and style context
              |
              v
       AI generates a draft
              |
              v
      Deterministic safety checks
              |
              v
        Draft is ready
              |
              v
 Separate outbound authorization gates
              |
       all pass? ---- no ---> Keep as draft
              |
             yes
              v
   Exact configured recipient only
              |
              v
       Connector send endpoint
```

The diagram describes the intended live path and its separate authorization boundary. Actual delivery remains dependent on connector configuration and device-level testing.

## AI model providers

CONVOMITRA supports two text-generation paths:

| Provider | Role |
| --- | --- |
| NVIDIA Nemotron | Hosted model provider; default for the live dashboard |
| Ollama | Optional local model runtime |

The live dashboard defaults to NVIDIA Nemotron Ultra and requires `NVIDIA_API_KEY`. Set `CONVOMITRA_LLM_PROVIDER=ollama` to use Ollama instead. The local simulator defaults to `phi3:mini`.

When a hosted model is selected, relevant conversation history and owner-authored style examples are sent to that model provider. Review the provider's data handling terms before using real private conversations. A local Ollama setup keeps model inference on the local machine, but WhatsApp connector data and any other configured services still need their own privacy review.

## Getting started

### Requirements

- Python 3.11 or newer.
- Node.js 20 or newer and npm.
- Git.
- A WhatsApp account that can use Linked Devices.
- Ollama for local inference, or an NVIDIA API key for hosted Nemotron inference.

### 1. Clone the repository

```bash
git clone https://github.com/subircodz/convomitra.git
cd convomitra
git checkout feature/history-learning-dashboard
```

### 2. Install the Python project

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

### 3. Configure environment variables

Copy the example file if present:

```bash
cp .env.example .env
```

Add the required model-provider credential to the local `.env` file. For NVIDIA, set `NVIDIA_API_KEY`. Never commit `.env`, paste API keys into issues, or share terminal output containing secrets.

The project loads environment variables from the repository-root `.env` file when the Python dashboard starts. Existing shell environment variables take precedence.

To use local Ollama instead, configure:

```dotenv
CONVOMITRA_LLM_PROVIDER=ollama
CONVOMITRA_OLLAMA_MODEL=phi3:mini
```

Make sure Ollama is running and the model is available:

```bash
ollama pull phi3:mini
ollama list
```

### 4. Install and start the WhatsApp connector

Open a terminal:

```bash
cd whatsapp-connector
npm install
npm run typecheck
npm start
```

Scan the QR code using WhatsApp > Linked Devices > Link a Device. Connector data and linked-device credentials are stored under `whatsapp-connector/.data/`. Keep this directory private. Anyone with access to the linked-device credentials may be able to access the WhatsApp account.

### 5. Start the dashboard

Open a second terminal from the repository root:

```bash
cd ~/convomitra
source .venv/bin/activate
python -m convomitra.dashboard
```

Open [http://127.0.0.1:8780](http://127.0.0.1:8780).

The dashboard uses the local connector API token from the connector's ignored `.data` directory. Do not expose either local service to a LAN or the public internet.

### 6. Select and review contacts

In the dashboard:

1. Find the contact in the synced contacts list.
2. Explicitly select the private contact as a candidate.
3. Import available history for selected contacts.
4. Review the detected communication-style observations.
5. Confirm the relationship, tone, and language settings yourself.
6. Approve the reviewed profile before expecting live drafts for that contact.

Selecting a candidate and approving a communication profile are separate checks. Neither action alone authorizes outbound delivery.

## Configuration reference

The following variables are read by the current connector or dashboard where applicable.

| Variable | Purpose | Default / behavior |
| --- | --- | --- |
| `NVIDIA_API_KEY` | Hosted NVIDIA authentication | Required when NVIDIA is selected |
| `CONVOMITRA_LLM_PROVIDER` | Live model provider | `nvidia` |
| `CONVOMITRA_NVIDIA_MODEL` | NVIDIA model identifier | Nemotron Ultra default |
| `CONVOMITRA_NVIDIA_TIMEOUT` | Hosted request timeout | `180` seconds |
| `CONVOMITRA_OLLAMA_MODEL` | Local model identifier | `phi3:mini` |
| `CONVOMITRA_OLLAMA_URL` | Local Ollama endpoint | `http://127.0.0.1:11434` |
| `CONVOMITRA_ENABLE_OUTBOUND_DISPATCH` | Master outbound dispatch switch | Disabled unless exactly `true` |
| Per-contact automatic-reply switch | Separate permission shown on each approved profile card | Off by default; requires a selected candidate and approved profile |
| `CONVOMITRA_TIMEZONE` | Connector schedule timezone | `Asia/Kolkata` |
| `CONVOMITRA_ACTIVE_START` | Start of active reply window | `02:30` |
| `CONVOMITRA_ACTIVE_END` | End of active reply window | `07:30` |
| `CONVOMITRA_MAX_NIGHTLY_CONTACTS` | Maximum distinct contacts per local day | Defaults to 5 and is capped at 5 |
| `CONVOMITRA_MEDIA_RETENTION_DAYS` | Local media retention | 7 days |

The active reply window and distinct-contact limit apply to the connector's guarded send path. A contact slot is reserved when the first outbound attempt is made for that contact on that local calendar day; failed or ambiguous attempts still consume that slot.

## Privacy and security

CONVOMITRA may process highly personal conversation content. Treat its local data as sensitive.

- Keep `.env`, connector `.data/`, linked-device credentials, and local databases out of source control.
- Keep the dashboard and connector API bound to loopback.
- Do not expose local API ports to the internet.
- Use only contacts and conversations you are authorised to process.
- Understand that hosted AI providers receive the context sent to them.
- Review WhatsApp terms, applicable privacy obligations, and local laws.
- Do not use the project for spam, bulk messaging, unsolicited outreach, or harassment.
- Prefer a secondary/test WhatsApp account while evaluating the unofficial connector.
- No unofficial WhatsApp integration can guarantee that an account will not be restricted.

Deleting `whatsapp-connector/.data/` removes the local connector database and linked-device session; pairing will be required again. Do not delete this directory as a troubleshooting shortcut unless you intend to remove that local state.

## Development status

| Component | Current status |
| --- | --- |
| Python conversation engine | Implemented with automated tests |
| Contact approval and profile stores | Implemented |
| Reviewed relationship, tone, and language integration | Implemented and regression-tested |
| Contact-isolated owner-style examples | Implemented and regression-tested |
| NVIDIA and Ollama text-generation adapters | Implemented; language quality requires ongoing evaluation |
| Local dashboard | Initial working dashboard implemented |
| QR-linked WhatsApp connector | Experimental; device-level behavior must be validated |
| WhatsApp history import | Implemented for history actually received by the connector |
| Media download and processing components | Partial; not a complete live multimodal pipeline |
| Guarded connector send endpoint | Implemented with strict gates; not general-purpose sending |
| Group monitoring and automatic group replies | Not enabled end to end |
| Production readiness | Not established |

Run the Python tests and lint checks from the repository root:

```bash
source .venv/bin/activate
ruff check src tests
pytest -q
```

Run connector type checking from `whatsapp-connector/`:

```bash
npm run typecheck
```

## Frequently asked questions

### What is CONVOMITRA?

CONVOMITRA is an experimental self-hosted AI-powered WhatsApp personal communication assistant. It uses selected conversation history and owner-reviewed contact settings to prepare context-aware replies.

### Is CONVOMITRA a WhatsApp chatbot?

It is not a general-purpose chatbot or bulk messaging bot. It is designed as a personal communication assistant for selected private contacts, with explicit contact approval and separate delivery authorization.

### Can CONVOMITRA automatically reply to WhatsApp messages?

The connector contains an experimental guarded live-reply path. Automatic delivery is not enabled by default. It requires the master environment switch, an approved and enabled private-contact candidate, that contact’s automatic-reply permission, Automatic operating mode, and an allowed active time window. Switching to Manual stops automatic replies globally immediately. Switching back to Automatic restores eligibility; no timed manual-takeover pause is applied.

### Why does CONVOMITRA generate a draft but not send it?

The most common reason is that outbound dispatch is disabled, the contact is not approved and enabled, its per-contact automatic-reply permission is off, or the schedule is closed. Check the connector health response for `outboundDispatchEnabled`. If it is `false`, delivery is disabled regardless of the dashboard's operating mode.

### Can CONVOMITRA reply to WhatsApp groups?

Group and broadcast replies are not enabled in the current live personal-reply path. The official WhatsApp Business Platform also has restrictions around group access and does not provide unrestricted access to arbitrary existing personal WhatsApp groups.

### Does CONVOMITRA understand my personal writing style?

The current pipeline can use bounded owner-authored examples from the same contact's conversation history and apply reviewed profile settings. This is contextual retrieval, not model fine-tuning. It must not treat an unconfirmed AI draft as something the owner actually wrote.

### Does it know whether someone is a friend, manager, or family member?

Relationship is an owner-reviewed setting, not something inferred from playful wording or emoji use. The system may observe writing-style signals, but the owner confirms the relationship when it matters.

### Which languages are supported?

The project is designed to support English, Hinglish, Romanised Bengali, Assamese script, and Romanised Assamese. Actual detection and generation quality vary by model and need continued testing. Language observations are heuristic and should not be treated as perfect classification.

### Does CONVOMITRA run locally?

The dashboard, connector, and local database run on the owner's machine. AI inference can use local Ollama or a hosted NVIDIA model. When a hosted model is selected, relevant conversation context is sent to that provider.

### Is the WhatsApp integration official or ban-safe?

No. The QR-linked connector is an unofficial WhatsApp Web-compatible integration. It is not the official WhatsApp Business Platform, is not endorsed by Meta, and cannot be described as ban-safe.

### Is CONVOMITRA production-ready?

No. It is an early-stage engineering project. Core components have tests, but end-to-end behavior, platform compatibility, language quality, privacy controls, and operational reliability require further work.

## Project documentation

- [Dashboard design direction](docs/DASHBOARD_DESIGN.md)
- [Communication style learning](docs/STYLE_LEARNING.md)
- [History import and style review](docs/HISTORY_IMPORT_AND_STYLE_REVIEW.md)
- [Media and voice understanding](docs/MEDIA_UNDERSTANDING.md)
- [Model evaluation](docs/MODEL_EVALUATION.md)
- [WhatsApp linked-device connector investigation](docs/WHATSAPP_LINKED_DEVICE.md)
- [WhatsApp connector README](whatsapp-connector/README.md)

## Project goals

CONVOMITRA explores a practical question: can a personal AI assistant help someone keep up with selected conversations while respecting context, identity, privacy, and control?

The project prioritises transparent behavior, testable rules, and owner control over aggressive automation.

---

**CONVOMITRA**  
*Your conversations. Your voice. Your AI.*

Keywords: CONVOMITRA, personal AI assistant, WhatsApp AI assistant, self-hosted AI communication assistant, context-aware WhatsApp replies, Python WhatsApp integration, Ollama WhatsApp assistant, NVIDIA Nemotron, multilingual messaging assistant, contact-aware conversational AI.
