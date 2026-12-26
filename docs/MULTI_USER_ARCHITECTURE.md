> **Future/experimental scope:** This document describes the planned and partially implemented multi-user direction. It is not a supported feature of the current single-owner release. Do not expose the gateway or onboard other accounts based on this document. Tenant isolation, restart recovery, and real second-account validation remain release gates.

# Invite-only multi-user architecture

## Product boundary

CONVOMITRA will initially support one owner/admin and up to three invited members.
There is no public self-registration. The owner creates single-use invitations;
each invite has an expiry and can create exactly one account.

## Isolation model

Do not retrofit tenant IDs into every query in the existing single-user databases
as the first migration. Run one isolated application runtime per account:

- Separate application SQLite database.
- Separate WhatsApp connector SQLite database and media directory.
- Separate Baileys authentication/session directory.
- Separate connector API token and loopback port.
- Separate application/connector process environment and logs.
- Separate model-provider configuration and automation settings.

The central account service owns only account identities, invitations and browser
sessions. It must not read or proxy tenant message data directly.

A tenant runtime must be provisioned from a fixed server-side account ID. Never
accept filesystem paths, ports, database names, connector URLs or process arguments
from browser input. Use an allowlisted runtime registry and strict path resolution.

## Authentication requirements

- Passwords use PBKDF2-HMAC-SHA256 with per-account random salts.
- Invitation, session and CSRF tokens are random opaque values; only SHA-256
  token hashes are stored.
- Invitations are single-use, expire, and are issued only by an active admin.
- Session cookies must be HttpOnly, Secure, SameSite=Lax or Strict, and scoped
  to the application host. Rotate the session at login.
- Mutating browser requests require a per-session CSRF token and Origin checking.
- Login and invitation redemption require rate limiting.
- Disable/revoke operations immediately invalidate sessions.
- Generic login errors must not disclose whether a username exists.
- Never log passwords, invitation tokens, session cookies, CSRF tokens, QR codes
  or WhatsApp API tokens.

## Availability behavior

The static frontend can remain available while the Parrot host is offline.
It must distinguish account-service unavailability from a tenant WhatsApp
connector being disconnected. The requested offline message is:
"CONVOMITRA is currently offline. Please contact Subir to turn on the server."

## Zero-cost initial deployment

- Cloudflare Pages can host the static frontend on its free pages.dev hostname.
- A Cloudflare Quick Tunnel can be used for temporary testing, but its hostname
  is ephemeral and is not a production identity. A stable named hostname and
  Cloudflare Access custom-hostname setup require a domain.
- Keep the database and WhatsApp session files on the Parrot host with backups.
- The Parrot machine, internet connection and tunnel must be online for tenant
  automation to operate.

## Delivery gates

1. Account-store tests pass.
2. HTTP authentication, cookie, CSRF, origin and rate-limit integration tests pass.
3. All dashboard routes require a valid session; inbound connector callbacks use
   a separate per-tenant machine credential and cannot use browser sessions.
4. Tenant runtime provisioning, startup, health, shutdown and restart are tested.
5. Connector data paths and ports are configurable and isolated per tenant.
6. Cross-tenant negative tests prove that no account can access another account's
   data, connector, QR code, settings or actions.
7. Existing owner data is backed up and migrated without changing automation mode,
   schedule, approvals or outbound-dispatch settings.
8. A real second WhatsApp account is paired and tested before inviting anyone.

## Current implementation status

The account persistence foundation is implemented in
`src/convomitra/core/accounts.py` with unit tests in `tests/test_accounts.py`.
It is not yet connected to the HTTP dashboard or tenant runtime supervisor.
Do not expose the dashboard publicly until delivery gates 2-8 are complete.


## Gateway implementation status

The invite-only gateway is implemented in `src/convomitra/gateway.py` and is launched with `convomitra-gateway`. It provides password login, invitation redemption, email OTP verification, optional Google OIDC sign-in, session cookies, CSRF and Origin checks for authenticated mutations, basic in-memory rate limits, administrator invitation/account controls, and an authenticated proxy to workspaces.

The owner/admin account proxies to the existing single-user dashboard at `127.0.0.1:8780`. Invited member accounts receive a separate application database, connector database/media/auth directory, connector token, dashboard process and connector process. Member connector outbound dispatch is disabled by default. Child tenant processes do not inherit the owner's NVIDIA or SMTP secrets and do not load the project `.env` file.

Google sign-in is Google-first and uses an adapter boundary for future OIDC providers. It is not available until Google client credentials and a public base URL are configured. Members must verify an email address during invitation redemption; the owner can link a verified email from the administrator screen. Email OTP requires SMTP configuration. The OTP pepper is stored in a private gateway data file unless explicitly supplied through the environment.

This is an implementation milestone, not production certification. The in-process supervisor has not yet been validated against host crashes, concurrent gateway restarts, or a real second WhatsApp pairing. The owner workspace intentionally remains on existing data paths; no owner database, WhatsApp session, automation setting, schedule or approval was migrated or changed.

Do not expose the gateway publicly until CI and local host integration checks pass. Expose only gateway port 8080 through a tunnel. Never expose tenant dashboard or connector ports directly. Complete real two-account negative tests and restart recovery before inviting other people.


## Public portal and offline fallback

The free Cloudflare Pages site in `cloudflare/pages` serves the static login
portal independently of the Parrot host. Its Pages Worker proxies only the
login/API/workspace routes to the gateway and adds a shared edge secret. Keep
`CONVOMITRA_EDGE_PROXY_SECRET` private on the gateway and set the same value
as the Pages `PROXY_SECRET` secret. The worker forwards the Pages hostname and
HTTPS scheme so CSRF Origin checks and Google OAuth redirects use the stable
`pages.dev` origin. If the backend is unreachable, the static page remains
available and shows the configured offline message.

The temporary Quick Tunnel URL is stored as the Pages `BACKEND_ORIGIN` secret.
It changes when a Quick Tunnel restarts, so update that secret after each
restart. The `pages.dev` frontend hostname remains stable and does not require
a purchased domain.
