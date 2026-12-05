# CONVOMITRA

<p align="center">
  <img src="assets/brand/convomitra-mark.svg" alt="CONVOMITRA logo" width="112">
</p>

<h1 align="center">CONVOMITRA</h1>

<p align="center"><strong>Your conversations. Your voice. Your AI.</strong></p>

**CONVOMITRA is an experimental, self-hosted AI communication assistant for selected WhatsApp conversations.** It combines a Python conversation engine and local dashboard with a Node.js WhatsApp linked-device connector.

It is designed to prepare context-aware replies using available conversation history and owner-reviewed communication profiles. Message generation and message delivery are separate operations, with explicit checks around contact selection, profile approval, operating mode, schedule, and outbound authorization.

> **Project status:** Early development and device-level experimentation. The local dashboard, QR-linked connector, history import, contact review, profile synchronization, and live AI draft pipeline are implemented on the `feature/history-learning-dashboard` branch. The integration uses an unofficial WhatsApp Web-compatible client. It is not production-ready, officially supported by Meta, ban-safe, or risk-free.

## At a glance

- **Language/runtime:** Python 3.11+, Node.js 20+
- **Storage:** SQLite
- **Dashboard:** Local web interface at `http://127.0.0.1:8780`
- **Connector API:** Local API at `http://127.0.0.1:8765`
- **AI providers:** NVIDIA Nemotron or local Ollama
- **Messaging:** Experimental WhatsApp linked-device integration
- **Repository:** [github.com/subircodz/convomitra](https://github.com/subircodz/convomitra)

## Features

### WhatsApp connector

- QR pairing through WhatsApp Linked Devices.
- Persistent linked-device credentials.
- Local storage of synced contacts, chats, and message events.
- Best-effort WhatsApp history synchronization.
- Explicit selection and revocation of private-contact candidates.
- Authenticated local API for connector data and operations.
- Metadata capture and local download of supported incoming media from selected private contacts.

WhatsApp controls which history is made available. Requesting history synchronization does not guarantee that every historical message will arrive. Historical media is not automatically backfilled.

### Local dashboard

- Connector connection and pairing status.
- Synced-contact visibility and candidate selection.
- History import for selected private contacts.
- Contact-isolated writing-style observations based on owner-authored messages.
- Owner review of relationship, tone, and language settings.
- Operating-mode and schedule controls.

The dashboard and connector API bind to loopback (`127.0.0.1`). Do not expose either service to the internet or a public network.

### Context-aware reply drafting

For an eligible incoming private message, the Python pipeline:

1. Checks whether the sender is a selected private-contact candidate.
2. Checks whether the contact has an approved owner-reviewed profile.
3. Synchronizes available history for that selected contact.
4. Applies the reviewed relationship, tone, and language settings.
5. Builds the conversation context and calls the configured model provider.
6. Applies the reply and delivery safeguards.

Incoming bursts are briefly coalesced per contact and processed sequentially. The history snapshot is bounded by the triggering message timestamp, preventing later messages from leaking into an earlier reply's context.

Style learning is prompt-time context retrieval. It is **not** automatic model fine-tuning. The system uses owner-authored messages as style examples; unconfirmed AI drafts must not be treated as examples of the owner's actual writing.

### Contact-specific communication profiles

The system can observe language and script patterns, Romanised language and code-switching, message length, punctuation, emoji frequency, and writing-style signals.

These observations are not relationship facts. The owner must review and confirm relationship information. A saved relationship label is a starting point, not permanent proof of a relationship.

### Guarded outbound delivery

Generating a reply and sending it are separate operations.

Automatic delivery requires all relevant gates to pass:

- The connector's global `CONVOMITRA_ENABLE_OUTBOUND_DISPATCH` switch is explicitly enabled.
- The sender is a selected private-contact candidate.
- The contact's communication profile is reviewed and approved.
- Automatic replies are enabled for that individual contact.
- The connector is in Automatic mode.
- The configured active reply window is open.
- The WhatsApp session is connected and the final connector checks pass.

**Outbound dispatch is disabled by default.** Selecting Automatic in the dashboard does not override the global environment switch. Group and broadcast sending is blocked. Manual mode acts as a global stop.

Do not enable automatic delivery until you understand the recipient restrictions, schedule, privacy implications, and risks of unofficial WhatsApp automation. Test with a secondary account first.

## Invite-only multi-user gateway

An experimental invite-only gateway is available on
`feature/invite-only-multitenant-foundation`. It provides administrator
bootstrap, single-use invitations, email OTP verification, optional Google
sign-in, and separate member workspaces. Only the gateway should be exposed
through a tunnel. The existing owner dashboard and WhatsApp connector remain
loopback-only.

See [Gateway setup](docs/GATEWAY_SETUP.md) and
[Multi-user architecture](docs/MULTI_USER_ARCHITECTURE.md) before enabling it.
The gateway is not yet production-certified: complete the real two-account
isolation and restart checks in the setup guide before inviting other people.

## How it works

```text
Incoming private WhatsApp message
              |
              v
     WhatsApp connector receives it
              |
              v
       Is contact selected?
              |
        yes   |   no -> Ignore
              v
    Is profile owner-approved?
              |
        yes   |   no -> Skip
              v
   Sync available conversation history
              |
              v
 Apply contact profile and style context
              |
              v
        Generate a reply draft
              |
              v
      Apply deterministic checks
              |
              v
       Draft is ready for review
              |
              v
     Separate delivery authorization
              |
       all gates pass?
          /       \
        no         yes
        |           |
        v           v
   Keep draft   Send to the
                approved recipient
```

Actual delivery depends on configuration and device-level testing. A generated draft does not by itself authorize a message to be sent.

## AI model providers

| Provider | Use |
| --- | --- |
| NVIDIA Nemotron | Hosted model provider; default for the live dashboard |
| Ollama | Optional local model runtime |

The dashboard defaults to NVIDIA Nemotron and requires an `NVIDIA_API_KEY` when NVIDIA is selected. To use Ollama, set `CONVOMITRA_LLM_PROVIDER=ollama`. The local simulator defaults to `phi3:mini`.

When a hosted model is selected, relevant conversation history and owner-authored style examples are sent to that provider. Review its data-handling terms before using real private conversations. Local inference with Ollama does not remove the need to protect WhatsApp data, local databases, or linked-device credentials.

---

## Getting started

These instructions describe a fresh setup on Linux (including Ubuntu, Debian, and Parrot OS). The connector and dashboard run in **two separate terminals**.

### 1. Install the prerequisites

You need:

- Git
- Python 3.11 or newer
- Node.js 20 or newer
- npm
- An NVIDIA API key, or a working local Ollama installation
- A WhatsApp account with access to Linked Devices

Check the installed versions:

```bash
git --version
python3 --version
node --version
npm --version
```

If a command is missing or your version is too old, install or upgrade that prerequisite before continuing.

### 2. Clone the project

Clone the development branch that contains the current dashboard and live reply pipeline:

```bash
git clone --branch feature/history-learning-dashboard --single-branch https://github.com/subircodz/convomitra.git
cd convomitra
```

All commands below assume your terminal is in the repository root unless a step says otherwise.

### 3. Create the Python virtual environment

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

The editable install makes the `convomitra` package available to the Python commands used below. Keep the virtual environment activated when running the dashboard.

### 4. Configure the AI provider

Create your local environment file:

```bash
cp .env.example .env
nano .env
```

For NVIDIA, add your API key:

```dotenv
NVIDIA_API_KEY=your_nvidia_api_key
CONVOMITRA_LLM_PROVIDER=nvidia
```

Keep the model setting from `.env.example` unless you intentionally want to use a different supported NVIDIA model.

For local Ollama instead, configure:

```dotenv
CONVOMITRA_LLM_PROVIDER=ollama
CONVOMITRA_OLLAMA_MODEL=phi3:mini
```

Then make sure Ollama is running and the model is installed:

```bash
ollama pull phi3:mini
ollama list
```

Do not put quotation marks around the values unless they are actually part of the value. Never commit `.env`, paste API keys into issues, or share terminal output containing secrets.

### 5. Install the WhatsApp connector dependencies

Open a terminal in the repository root, then run:

```bash
cd whatsapp-connector
npm install
npm run typecheck
```

If the type check reports errors, resolve them before starting the connector.

### 6. Start and pair the WhatsApp connector

In the same terminal, still inside `whatsapp-connector`, run:

```bash
npm start
```

A QR code should appear in the terminal. On your phone:

1. Open WhatsApp.
2. Open **Settings** (or the menu) and choose **Linked Devices**.
3. Choose **Link a Device**.
4. Scan the QR code shown in the terminal.
5. Wait for the connector logs to confirm that the WhatsApp session is connected.

Keep this terminal open while using the manual-start setup. The connector creates its local database, API token, media directory, and linked-device credentials under:

```text
whatsapp-connector/.data/
```

**Treat this directory as private.** Someone with access to the linked-device credentials may be able to access the WhatsApp account. Do not upload it, share it, or commit it.

### 7. Start the Python dashboard

Keep the connector running. Open a **second terminal** and change to the repository root. For example, if you cloned it into your home directory:

```bash
cd ~/convomitra
source .venv/bin/activate
python -m convomitra.dashboard
```

Open the dashboard in your browser:

[http://127.0.0.1:8780](http://127.0.0.1:8780)

The dashboard reads the connector's local API token from `whatsapp-connector/.data/api-token`. Start the connector before starting the dashboard.

### 8. Verify the connector API

The API requires a Bearer token. A plain request to `/health` without the token is expected to return `Unauthorized`; that response alone does not mean the connector is down.

From the repository root, run:

```bash
TOKEN="$(cat whatsapp-connector/.data/api-token)"
curl -sS -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8765/health
unset TOKEN
```

The connector should return its health information. Do not print, publish, or share the token itself.

### 9. Review contacts before using reply drafting

In the dashboard:

1. Find the contact in the synced contacts list.
2. Explicitly select the private contact as a candidate.
3. Import the available history for that contact.
4. Review the detected communication-style observations.
5. Confirm the relationship, tone, and language settings yourself.
6. Approve the reviewed profile before expecting live drafts for that contact.

Selecting a candidate and approving a profile are separate steps. Neither step alone authorizes outbound delivery.

### 10. Keep outbound delivery disabled while evaluating

The global outbound switch is off unless `CONVOMITRA_ENABLE_OUTBOUND_DISPATCH=true` is explicitly configured in the connector process environment. The connector also requires the per-contact and dashboard authorization checks described above.

For initial evaluation, leave outbound delivery disabled and verify that drafts and context are correct before considering any live sending. Do not enable it simply because the dashboard shows Automatic mode.

---

## Running it again later

For the manual setup, start the connector first:

```bash
cd ~/convomitra/whatsapp-connector
npm start
```

Then, in a second terminal, start the dashboard:

```bash
cd ~/convomitra
source .venv/bin/activate
python -m convomitra.dashboard
```

If you have separately configured a systemd user service to manage the connector, **do not also run `npm start` manually**. The service owns the connector process. Check it with:

```bash
systemctl --user status convomitra-whatsapp.service
```

View its logs with:

```bash
journalctl --user -u convomitra-whatsapp.service -f
```

The dashboard remains a separate Python process unless you have configured a separate service for it. Do not start a second connector on port `8765`; that causes an `EADDRINUSE` port conflict.

## Configuration reference

| Variable | Purpose | Default / behavior |
| --- | --- | --- |
| `NVIDIA_API_KEY` | NVIDIA authentication | Required when NVIDIA is selected |
| `CONVOMITRA_LLM_PROVIDER` | Live model provider | `nvidia` |
| `CONVOMITRA_NVIDIA_MODEL` | NVIDIA model identifier | Nemotron Ultra default |
| `CONVOMITRA_NVIDIA_TIMEOUT` | Hosted request timeout | 180 seconds |
| `CONVOMITRA_OLLAMA_MODEL` | Local model identifier | `phi3:mini` |
| `CONVOMITRA_OLLAMA_URL` | Local Ollama endpoint | `http://127.0.0.1:11434` |
| `CONVOMITRA_ENABLE_OUTBOUND_DISPATCH` | Global outbound permission | Disabled unless exactly `true` |
| `CONVOMITRA_TIMEZONE` | Connector schedule timezone | `Asia/Kolkata` |
| `CONVOMITRA_ACTIVE_START` | Initial active-window start | `02:30` |
| `CONVOMITRA_ACTIVE_END` | Initial active-window end | `07:30` |
| `CONVOMITRA_MAX_NIGHTLY_CONTACTS` | Maximum distinct contacts per local day | Defaults to 5; values are capped at 5 |
| `CONVOMITRA_MEDIA_RETENTION_DAYS` | Local media retention | 7 days |

The dashboard's saved schedule and operating mode are persisted in the connector database and take precedence over the initial environment defaults after they have been saved. A contact must also have its own automatic-reply permission enabled.

A contact slot is reserved when the first outbound attempt is made for that contact on that local calendar day. Failed or ambiguous attempts still consume that slot.

## Troubleshooting

### Dashboard says the connector is disconnected

- Confirm the connector process or systemd service is running.
- Confirm that WhatsApp is still linked on the phone.
- Check the connector logs for pairing, authentication, or connection errors.
- Confirm that `whatsapp-connector/.data/api-token` exists and that the dashboard can read it.

### `curl http://127.0.0.1:8765/health` returns `Unauthorized`

This is expected when the Bearer token is omitted. Use the authenticated health-check command in step 8.

### `EADDRINUSE` on port 8765

Another connector process is already listening on the port. Do not start a second copy. If you use systemd, let systemd manage the connector and stop any manually started copy.

### Dashboard cannot find the connector token

Start the connector first and wait for it to create `whatsapp-connector/.data/api-token`. Then restart the dashboard.

### NVIDIA authentication fails

Check that `NVIDIA_API_KEY` is set in the repository-root `.env` file, that the key is valid, and that the dashboard was started after the environment file was updated. Do not paste the key into logs or support requests.

## Privacy and security

CONVOMITRA may process highly personal conversation content. Treat all local data as sensitive.

- Keep the repository-root `.env` file private.
- Keep `whatsapp-connector/.data/` private; it contains the linked-device session, API token, database, and downloaded media.
- Do not commit credentials, databases, message history, or media.
- Keep the dashboard and connector API bound to loopback.
- Do not expose local API ports to the internet or LAN.
- Only process contacts and conversations you are authorised to access.
- Understand that hosted AI providers receive the context sent to them.
- Review WhatsApp terms, applicable privacy obligations, and local laws.
- Do not use the project for spam, bulk messaging, unsolicited outreach, or harassment.
- Prefer a secondary/test WhatsApp account while evaluating the unofficial connector.

## Limitations

- This is an unofficial linked-device integration and may break when WhatsApp changes its protocol.
- WhatsApp controls which historical messages are synchronised; a full history import is not guaranteed.
- Historical media is not automatically backfilled.
- Media download does not mean the content is understood; image/video interpretation and voice-note transcription require separate capabilities.
- Style learning retrieves context at prompt time; it does not fine-tune the model.
- Long-term relationship milestones outside the available conversation context may not be retained reliably.
- No guarantee is made that an account will avoid restrictions when using an unofficial WhatsApp client.

## Development checks

From the repository root, with the virtual environment activated:

```bash
pytest
ruff check .
```

For the connector:

```bash
cd whatsapp-connector
npm run typecheck
```

---

**CONVOMITRA is an experimental personal project.** Use it carefully, review every permission, and keep control of what it is allowed to send.
