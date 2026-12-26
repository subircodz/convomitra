# CONVOMITRA remote access

This document covers the experimental gateway deployment only. It is not
required for the supported single-owner local installation in the root
[README](../README.md).

## Experimental gateway topology

- Cloudflare Pages hosts the static portal.
- The Pages Worker forwards authenticated application requests to the gateway
  using a private proxy secret.
- A Cloudflare Quick Tunnel provides temporary HTTPS connectivity to the
  gateway on the host machine.
- The gateway listens on `127.0.0.1:8080`.
- The owner dashboard (`127.0.0.1:8780`) and WhatsApp connector
  (`127.0.0.1:8765`) must remain private.

The gateway and member-runtime features are experimental and are not
production-certified. Do not expose the gateway publicly or invite other
accounts until the authentication, tenant-isolation, real second-account, and
restart-recovery checks in [Gateway setup](../docs/GATEWAY_SETUP.md) have been
completed and independently reviewed.

Never expose ports 8780 or 8765 directly. Never commit `.env`,
`.gateway.env`, `.data/`, SQLite databases, API tokens, WhatsApp
credentials, QR codes, or message history.
