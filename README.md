# CONVOMITRA

<p align="center">
  <img src="assets/brand/convomitra-mark.svg" alt="CONVOMITRA logo" width="104">
</p>

<h1 align="center">CONVOMITRA</h1>
<p align="center"><strong>Your conversations. Your voice. Your AI.</strong></p>

CONVOMITRA is an **open-source, self-hosted AI communication assistant** built with Python and Node.js. It connects to a user's own WhatsApp linked device, organises locally stored conversation context, and helps prepare context-aware reply drafts through configurable AI providers such as NVIDIA and Ollama.

**Development status:** CONVOMITRA is an early-stage project under active development. It is not production-ready. The codebase, architecture, security controls, reliability, documentation, and deployment model need further testing and improvement. The project is being prepared for open-source collaboration so developers can inspect the implementation, report issues, contribute fixes, improve tests, and help make it more robust.

**Contributors are welcome.** Please read [CONTRIBUTING.md](CONTRIBUTING.md), review the [open issues](https://github.com/subircodz/convomitra/issues), and submit focused pull requests. Before proposing major architectural changes, open an issue to discuss the design.

**Current supported scope:** the documented setup is a single-owner, self-hosted installation. Each developer or user must run an independent instance and use their own WhatsApp account, AI credentials, and local data. The invite-only gateway and multi-user runtime are experimental development work, not supported features.

**Platform support:** the documented single-owner setup is designed to run on Linux, Windows 11, and macOS 13.5 or newer. The Python dashboard and Node.js connector use cross-platform runtimes and filesystem APIs. Automated checks are configured for all three operating systems, but real WhatsApp pairing, native dependency installation, and account behaviour still need community testing on each platform. The optional invite-only gateway, systemd units, and local gateway setup script remain Linux-oriented experimental tooling and are not part of the supported cross-platform setup.

**Important:** the WhatsApp connector uses an unofficial WhatsApp Web-compatible client, not the official Meta WhatsApp Business Platform API. It may break or result in account restrictions. There is no ban-safe or risk-free guarantee.

> **Status and risk:** Experimental development software. Contributions and independent testing are encouraged, but do not treat this project as production-ready. The WhatsApp connector is unofficial and carries account and reliability risks.

## Why CONVOMITRA exists

CONVOMITRA was made from a deeply personal place: **I wanted to build an AI agent for Rinki Sarkar, the girl I love, that could engage her in thoughtful, everyday conversation and help her feel less alone when I could not always be there to talk.** She is the person at the heart of this project. What began as something made for her grew into an open-source exploration of whether a personal AI assistant can help keep conversations going with context-aware replies, while respecting the other person's preferences and boundaries.

You can also visit [The Cozy Knot Co.](https://thecozyknotco.pages.dev/).

This project is not meant to replace friendship, family, or genuine human connection. It is an exploration of how technology might help people stay connected when distance, busy schedules, or limited availability make conversation harder. Any real-world use must be transparent, consensual, and respectful. An AI assistant should never impersonate a person, pressure someone to respond, or continue contacting someone who does not want to engage.

That original motivation is also why CONVOMITRA focuses on conversation context, individual communication preferences, human review, and guarded message delivery. The software is still experimental, and its ability to support meaningful interaction must not be overstated.

## What is included

- **WhatsApp connector:** QR pairing, linked-device session storage, best-effort contact/chat/history sync, and a local authenticated API.
- **Python dashboard:** local contact review, history import, communication-profile review, schedule and operating-mode controls.
- **Reply drafting:** contact-specific context retrieval, configured model-provider calls, and deterministic safety checks.
- **Guarded delivery:** draft generation and message sending are separate. Outbound dispatch is disabled unless explicitly enabled in the connector environment and all contact, mode, schedule, and policy checks pass.
- **Local storage:** SQLite databases and WhatsApp session/media data stay on the machine running the application, except for context deliberately sent to a hosted AI provider.

## Requirements

- **Linux:** Ubuntu, Debian, Parrot OS, or a similar distribution
- **Windows:** 64-bit Windows with a supported Python and Node.js release (Windows 10/11 recommended)
- **macOS:** A currently supported macOS release with a supported Python and Node.js release
- Git
- Python 3.11 or newer
- Node.js 20.6 or newer and npm (Node.js 22 LTS recommended)
- A WhatsApp account that can use Linked Devices
- One AI option:
  - NVIDIA API key for the hosted NVIDIA provider, or
  - Ollama installed locally with a supported model

Check versions in a terminal. On Windows, use PowerShell or Command Prompt; on macOS/Linux, use Terminal:

```text
git --version
python --version
node --version
npm --version
```

On Windows, if `python` is not found, use `py --version` and the `py -3` launcher in the commands below.

## Fresh installation

Run these steps on the computer that will host your personal CONVOMITRA instance. Do not reuse another person's `.env`, database, WhatsApp session, API token, or backup.

### 1. Clone the repository

```bash
git clone https://github.com/subircodz/convomitra.git
cd convomitra
```

### 2. Install the Python application

**Windows (PowerShell):**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

If PowerShell blocks virtual-environment activation, use Command Prompt and run `.venv\Scripts\activate.bat`, then run the two `python -m pip` commands above.

**macOS and Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

### 3. Configure your AI provider

Create your own private environment file.

**Windows (PowerShell):**

```powershell
Copy-Item .env.example .env
```

**macOS and Linux:**

```bash
cp .env.example .env
chmod 600 .env
```

On Windows, keep the repository and its `.env` file inside your own user account and do not share it. Windows does not use the same POSIX file-permission model as Linux/macOS.

Edit `.env` and choose one provider.

**NVIDIA (hosted):**

```dotenv
NVIDIA_API_KEY=your_own_api_key
CONVOMITRA_LLM_PROVIDER=nvidia
```

Keep the model setting supplied in `.env.example`, unless you have verified another compatible model. Never commit or share your API key.

**Ollama (local):**

Set:

```dotenv
CONVOMITRA_LLM_PROVIDER=ollama
CONVOMITRA_OLLAMA_MODEL=phi3:mini
```

Then install and start Ollama using its official instructions, and pull the model:

```bash
ollama pull phi3:mini
ollama list
```

Ollama must be running and reachable at the configured `CONVOMITRA_OLLAMA_URL` (default `http://127.0.0.1:11434`). Local inference avoids sending prompt context to a hosted model provider, but it does not remove the need to secure local data.

### 4. Configure dashboard sign-in (required)

The dashboard requires an administrator account. For a local installation, use your own Google OAuth 2.0 Web application credentials.

1. Open the Google Cloud Console and create or select a project.
2. Configure the OAuth consent screen. If the app is in Testing mode, add your own Google account as a test user.
3. Create an OAuth Client ID with application type **Web application**.
4. Add this exact authorised redirect URI:

   `http://localhost:8780/auth/google/callback`

5. Copy the client ID and client secret into your private `.env` file.
6. Set `CONVOMITRA_ADMIN_EMAIL` to the same Google account email you will use to sign in.
7. Save the file. The first successful Google sign-in with that matching email receives the local administrator role.

Keep the Google client secret private. Do not use a production/public callback for this local-only setup. Email/password registration is a separate optional path and requires HTTPS plus a correctly configured SMTP server.

### 5. Install the WhatsApp connector

From the repository root:

```bash
cd whatsapp-connector
npm ci
npm run typecheck
```

### 6. Start and pair your own WhatsApp account

Start the connector:

```bash
npm start
```

A QR code should appear in the terminal. On your phone, open WhatsApp → Linked Devices → Link a Device, then scan the QR code.

The connector creates its own private data directory:

```text
whatsapp-connector/.data/
```

It contains the linked-device credentials, API token, local database, and downloaded media. Anyone who obtains the linked-device credentials may be able to access your WhatsApp account. Never upload, share, or commit this directory.

Keep the connector running. Do not start a second connector instance on the same port.

### 7. Start the dashboard

Open a second terminal, return to the repository root, activate the virtual environment, and start the dashboard.

**Windows (PowerShell):**

```powershell
cd path\to\convomitra
.\.venv\Scripts\Activate.ps1
python -m convomitra.dashboard
```

**macOS and Linux:**

```bash
cd /path/to/your/convomitra
source .venv/bin/activate
python -m convomitra.dashboard
```

Open [http://127.0.0.1:8780](http://127.0.0.1:8780).

The dashboard reads the connector API token from `whatsapp-connector/.data/api-token`, so start the connector first. Keep the dashboard and connector bound to loopback. Do not expose ports 8780 or 8765 to the internet or your LAN.

### 8. Check the connector

From the repository root:

**Windows (PowerShell):**

```powershell
$token = (Get-Content whatsapp-connector/.data/api-token -Raw).Trim()
Invoke-RestMethod -Uri "http://127.0.0.1:8765/health" -Headers @{ Authorization = "Bearer $token" }
Remove-Variable token
```

**macOS and Linux:**

```bash
TOKEN="$(cat whatsapp-connector/.data/api-token)"
curl -sS -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8765/health
unset TOKEN
```

The endpoint requires the Bearer token. An unauthenticated request returning `Unauthorized` is expected and does not, by itself, indicate that the connector is down.

### 9. Review contacts and keep sending disabled

In the dashboard:

1. Select only private contacts you are authorised to process.
2. Import the available history for a selected contact if needed.
3. Review the communication-style observations.
4. Confirm the relationship, tone, and language settings yourself.
5. Approve the contact profile before using live reply drafting.

For initial testing, leave outbound delivery disabled. Selecting Automatic mode does not override the global outbound-dispatch environment switch. Do not enable sending until you have tested drafts and understand every recipient, schedule, and safety restriction.

## Running CONVOMITRA later

Start the connector in one terminal:

```bash
cd /path/to/your/convomitra/whatsapp-connector
npm start
```

Start the dashboard in another terminal.

**Windows (PowerShell):**

```powershell
cd path\to\convomitra
.\.venv\Scripts\Activate.ps1
python -m convomitra.dashboard
```

**macOS and Linux:**

```bash
cd /path/to/your/convomitra
source .venv/bin/activate
python -m convomitra.dashboard
```

The optional systemd service files and `scripts/setup_gateway_local.sh` are Linux-specific. They are not required for the documented single-owner setup. Do not run the same process both manually and through a service manager, or you may get an `EADDRINUSE` port conflict.

## Configuration

The main environment settings include:

| Variable | Purpose | Default / behavior |
| --- | --- | --- |
| `NVIDIA_API_KEY` | NVIDIA authentication | Required when NVIDIA is selected |
| `CONVOMITRA_LLM_PROVIDER` | AI provider | `nvidia` |
| `CONVOMITRA_NVIDIA_MODEL` | NVIDIA model identifier | Set in `.env.example` |
| `CONVOMITRA_NVIDIA_TIMEOUT` | Hosted request timeout | Application default |
| `CONVOMITRA_OLLAMA_MODEL` | Local model identifier | `phi3:mini` |
| `CONVOMITRA_OLLAMA_URL` | Local Ollama endpoint | `http://127.0.0.1:11434` |
| `CONVOMITRA_ENABLE_OUTBOUND_DISPATCH` | Global send permission | Disabled unless exactly `true` |
| `CONVOMITRA_TIMEZONE` | Connector schedule timezone | `Asia/Kolkata` |
| `CONVOMITRA_ACTIVE_START` | Initial active-window start | `02:30` |
| `CONVOMITRA_ACTIVE_END` | Initial active-window end | `07:30` |
| `CONVOMITRA_MAX_NIGHTLY_CONTACTS` | Maximum distinct contacts per local day | Defaults to 5; values are capped at 5 |
| `CONVOMITRA_MEDIA_RETENTION_DAYS` | Local media retention | 7 days |

Saved dashboard settings may take precedence over initial environment defaults. Review the connector configuration and relevant source before changing delivery settings.

## Architecture

```text
Your WhatsApp account
        |
        | Linked Devices (QR pairing)
        v
Node.js connector (127.0.0.1:8765)
        |
        | authenticated local API
        v
Python dashboard + conversation engine (127.0.0.1:8780)
        |
        +---- SQLite and local media/session data
        |
        +---- NVIDIA API (hosted, if selected)
        |
        +---- Ollama (local, if selected)
```

The supported setup is one local owner instance. The experimental gateway and multi-user implementation are not required for this setup. Do not expose them publicly or invite other accounts; multi-user isolation and operational recovery still need separate validation.

## Privacy and security

Conversation histories, media, contact profiles, and linked-device credentials are highly sensitive. At minimum:

- Keep `.env`, `.gateway.env`, all `.data/` directories, databases, logs, backups, and WhatsApp auth/session folders private.
- Do not commit credentials, tokens, QR codes, chat exports, message history, media, or database files.
- Keep the dashboard and connector bound to loopback.
- Use your own API credentials and your own WhatsApp account. Never copy another installation's runtime data.
- Hosted model providers receive the conversation context sent to them. Review their data-handling terms before using real conversations.
- Only process conversations you are authorised to access.
- Do not use this project for spam, bulk messaging, unsolicited outreach, or harassment.
- Test with a secondary WhatsApp account before connecting an account you rely on.
- Review WhatsApp's current terms and applicable privacy laws.

The repository's `.gitignore` excludes common local secrets and runtime data, but that is not a substitute for checking `git status` and reviewing files before every commit.

## Limitations

- The WhatsApp integration is unofficial and may stop working when WhatsApp changes its protocol.
- WhatsApp controls which history is synchronised; a complete history import is not guaranteed.
- Historical media is not automatically backfilled.
- Downloading media does not mean that images, videos, or voice notes are understood.
- Style context is retrieved at prompt time; it is not model fine-tuning.
- Generated drafts can be wrong. Review them.
- No guarantee is made that use of an unofficial client will avoid account restrictions.

## How to contribute

CONVOMITRA needs developers who can help turn an experimental prototype into a more reliable and maintainable project. Useful areas include:

- **Reliability:** error handling, retries, process recovery, and connector stability.
- **Security and privacy:** authentication, local data protection, permission boundaries, and threat modelling.
- **Testing:** integration tests, realistic failure scenarios, and repeatable installation tests.
- **Architecture:** clearer module boundaries, maintainability, and documented interfaces.
- **Documentation:** setup guides, troubleshooting, diagrams, and examples verified on clean machines.
- **Accessibility and usability:** making the local dashboard easier to understand and operate.

Start with a small, reproducible issue or improvement. Do not include real WhatsApp conversations, personal data, credentials, tokens, or session files in issues, logs, screenshots, or pull requests. See [CONTRIBUTING.md](CONTRIBUTING.md) for the contribution process and [SECURITY.md](SECURITY.md) for responsible security reporting.

## Frequently asked questions

### What is CONVOMITRA?
CONVOMITRA is an experimental, open-source, self-hosted AI communication assistant. It uses a Python conversation engine, a local dashboard, and a Node.js WhatsApp linked-device connector to prepare context-aware reply drafts.

### Is CONVOMITRA production-ready?
No. It is under active development. Reliability, security, deployment, and multi-user support need further validation. Use it only if you understand the risks and can manage your own installation.

### Does CONVOMITRA use the official WhatsApp Business API?
No. The current connector uses an unofficial WhatsApp Web-compatible client. It is not the official Meta WhatsApp Business Platform API and may stop working or lead to account restrictions.

### Can I run my own copy?
The documented setup is designed for one owner on a self-managed machine. Each installation must use its own WhatsApp account, credentials, and local data. Do not reuse another person's session or database.

### Can developers contribute?
Yes. Developers can report bugs, improve tests and documentation, review security, and submit code changes. Read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request.

### Which technologies does CONVOMITRA use?
The current project uses Python, SQLite, Node.js, TypeScript, and a local web dashboard. AI inference can be configured with a hosted NVIDIA provider or local Ollama, subject to the project's current implementation and configuration.

## Development checks

From the repository root, activate the virtual environment first.

**Windows (PowerShell):**

```powershell
.\.venv\Scripts\Activate.ps1
ruff check src tests
pytest -q
```

**macOS and Linux:**

```bash
source .venv/bin/activate
ruff check src tests
pytest -q
```

For the connector, on all three platforms:

```bash
cd whatsapp-connector
npm ci
npm run typecheck
```

GitHub Actions runs the Python checks on Linux, Windows, and macOS with Python 3.11 and 3.13. It also installs and type-checks the WhatsApp connector on all three operating systems. A green workflow is the automated compatibility check; it does not replace testing WhatsApp pairing and real account behaviour on each platform.

## Project scope and licensing

This is currently a single-owner personal installation. A future multi-user release will require verified tenant isolation, account lifecycle controls, restart recovery, and real two-account testing before it can be described as supported.

CONVOMITRA is released under the [MIT License](LICENSE). You may use, copy, modify, and distribute the software subject to the licence terms. Third-party packages remain subject to their own licences. The MIT licence does not grant permission to use WhatsApp, Meta, NVIDIA, or other third-party services outside their terms.

---

**CONVOMITRA is experimental software.** You are responsible for your own deployment, credentials, data, and decisions about whether to enable message delivery.
