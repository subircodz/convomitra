# Linked-device history import and style review

## What is implemented

The Python importer reads the connector's SQLite database in read-only mode. It imports messages only for rows in the connector's explicit, enabled candidate list and only where the chat is private (is_group = 0). It preserves message IDs, sender direction, timestamps, and chronological order. Re-running the import is idempotent.

The importer writes to a separate application SQLite database. It does not modify or delete the connector database. Candidate selection and history import do not approve a contact; only an explicitly approved profile review enables drafting.

## Style profile inference

Profiles are derived only from owner-authored messages (from_me = 1) in that same contact's history. Incoming messages are imported for context but are never examples of the owner's style. Messages containing selected sensitive markers, email addresses, phone-like values, URLs, or media placeholders are excluded from style examples.

The first-pass profile describes:
- language and script signals, including Romanised Bengali, Romanised Assamese, Hinglish, and English-like patterns;
- possible code-switching;
- message length;
- playful-language signals and emoji frequency;
- a small number of owner-authored examples for review.

This is deterministic heuristic analysis, not model training. It cannot reliably infer every language or dialect from short text. Bengali and Assamese share a script; where the evidence is ambiguous the profile says so. Assamese-specific letters are only a weak signal, not a language guarantee.

Relationship is deliberately not inferred automatically. A message style alone cannot prove whether someone is an elder, manager, colleague, friend, or family member.

Inferred evidence and owner overrides are stored separately. Re-running analysis refreshes inferred evidence while preserving the owner's review state and overrides. The owner can review and save relationship, tone, and language overrides in the dashboard.

## Start the dashboard

From the repository root:

    python -m pip install -e ".[dev]"

Start the connector in one terminal:

    cd whatsapp-connector
    npm install
    npm run typecheck
    npm start

Complete QR pairing when awake. The connector stores its SQLite database and API token under whatsapp-connector/.data/.

In another terminal, from the repository root:

    python -m convomitra.dashboard

Open http://127.0.0.1:8780. The dashboard binds to loopback only. It reads the connector token locally and never displays it. Select contacts, then click "Sync history & analyse selected". Only selected private candidates are imported. For live text drafting, keep this dashboard running and configure the hosted NVIDIA provider or explicitly select local Ollama. NVIDIA Nemotron Ultra is the default live provider.

Paths can be overridden with:
- CONVOMITRA_CONNECTOR_DB
- CONVOMITRA_CONNECTOR_TOKEN
- CONVOMITRA_APP_DB
- CONVOMITRA_CONNECTOR_URL
- CONVOMITRA_DASHBOARD_PORT
- CONVOMITRA_OLLAMA_MODEL (default: phi3:mini)
- CONVOMITRA_OLLAMA_URL (default: http://127.0.0.1:11434)
- CONVOMITRA_OLLAMA_TIMEOUT (default: 90 seconds)
- CONVOMITRA_LLM_PROVIDER (`nvidia` by default; set to `ollama` for local inference)
- NVIDIA_API_KEY (required only when `CONVOMITRA_LLM_PROVIDER=nvidia`; keep it outside source control)
- CONVOMITRA_NVIDIA_MODEL (default: `nvidia/nemotron-3-ultra-550b-a55b`)
- CONVOMITRA_NVIDIA_URL (default: `https://integrate.api.nvidia.com/v1`)
- CONVOMITRA_NVIDIA_TIMEOUT (default: 180 seconds)
- CONVOMITRA_NVIDIA_MAX_TOKENS (default: 512)
- CONVOMITRA_NVIDIA_TEMPERATURE (default: 0.2)
- CONVOMITRA_NVIDIA_REASONING (`none` by default; set to `high` to enable reasoning)
- CONVOMITRA_ENABLE_OUTBOUND_DISPATCH (default: unset/false)
- CONVOMITRA_LIVE_REPLY_CONTACT_JID (default: unset; exact one-contact allowlist)

The default application database is ~/.local/share/convomitra/convomitra.sqlite3.

## Environment configuration

The dashboard and simulator load `.env` from the repository root at startup using python-dotenv. Create it from the tracked template:

    cp .env.example .env

Set `NVIDIA_API_KEY` in `.env` for the default NVIDIA provider. Shell-exported variables take precedence over file values. The real `.env` file and all `.env.*` files are ignored by Git, except the tracked `.env.example`. Do not commit credentials. Missing NVIDIA credentials stop generation with a clear configuration error; CONVOMITRA does not silently switch providers.

## Important boundaries

- QR pairing and real history sync must be tested on the owner's device.
- WhatsApp may provide only a limited history window. A successful sync is not proof that every old message was received.
- Historical media backfill is not implemented by this importer.
- Live inbound text from an enabled private candidate is forwarded to the local Python draft pipeline. The pipeline checks the Python approval store, imports the latest available history while excluding the triggering event, applies the reviewed contact profile, and asks the configured model provider for a draft. With NVIDIA selected, the bounded conversation context is sent to NVIDIA's hosted API; with Ollama selected, it stays on the local Ollama endpoint.
- A draft is printed in the connector terminal. `ready` means a draft passed deterministic checks, not that it was delivered.
- WhatsApp outbound dispatch is opt-in and off by default. It is enabled only when both `CONVOMITRA_ENABLE_OUTBOUND_DISPATCH=true` and `CONVOMITRA_LIVE_REPLY_CONTACT_JID` are set in the connector environment. The exact JID is enforced again by the connector send endpoint, so no other contact can receive an automatic reply. The connector also requires Automatic mode, an active reply schedule, an enabled candidate, no active manual takeover, and the daily contact limit. The dashboard operating-mode setting alone never enables sending.
- Group, broadcast, unselected, and unapproved contacts are excluded from the live drafting pipeline. Media-only messages are skipped for now.
- The history importer and style analyser do not send message text to NVIDIA. Live drafting sends the relevant bounded conversation history and prompt to NVIDIA only when the owner explicitly selects the NVIDIA provider.
- The connector itself is unofficial and carries platform/account risk. No ban-safe guarantee is possible.
