# Contributing to CONVOMITRA

Thanks for considering a contribution. CONVOMITRA is experimental, single-owner, self-hosted software. Contributions should preserve that scope unless a proposal explicitly discusses a future multi-user milestone.

## Before starting

1. Read the root [README](README.md) and [Security Policy](SECURITY.md).
2. Check existing issues and pull requests for related work.
3. For a significant change, open an issue first to discuss the design and impact.
4. Never include real WhatsApp data, contact details, chat exports, QR codes, linked-device credentials, API keys, tokens, databases, or logs containing personal information.

## Development setup

Python:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
ruff check src tests
pytest -q
```

WhatsApp connector:

```bash
cd whatsapp-connector
npm ci
npm run typecheck
```

Use synthetic fixtures and test accounts. Do not test against another person's conversations or account without explicit authorisation.

## Pull requests

- Keep changes focused and explain the problem they solve.
- Add or update tests for behavior changes.
- Update documentation and configuration examples when behavior changes.
- Preserve safe defaults: outbound message delivery must remain disabled unless a user explicitly configures and understands it.
- Do not add tracking, telemetry, remote access, or data exfiltration.
- Do not weaken authentication, contact approval, schedule limits, or message-safety checks without a documented threat analysis.
- Do not claim multi-user or production support without tenant-isolation tests, restart/recovery tests, and independent security review.
- Ensure secrets and generated runtime data are not staged.
- Describe manual testing and any known limitations in the pull request.

## Reporting security issues

Do not report vulnerabilities in a public issue or pull request. Follow [SECURITY.md](SECURITY.md).

## Community standards

All contributors are expected to follow the [Code of Conduct](CODE_OF_CONDUCT.md).
