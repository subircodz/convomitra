# Experimental multi-user architecture

> Not supported in the current release. CONVOMITRA currently supports a single-owner, local installation only. This document records the future multi-user design and the state of an experimental prototype. Do not expose the gateway publicly or invite other accounts based on this document.

## Product boundary

The supported product today is one owner running one local dashboard and one WhatsApp connector on a trusted computer. The gateway and tenant runtime are separate experimental work. They are not required for the setup in the root README.

## Intended isolation model

The preferred design is one isolated runtime per account rather than sharing a single WhatsApp connector or conversation database across tenants.

Each account runtime must have its own:

- Application database and local media directory.
- WhatsApp connector database and linked-device authentication directory.
- Connector API token and loopback port.
- Dashboard and connector processes, environment, and logs.
- Model-provider configuration and automation settings.

The central account service should own only account identities, invitations, and browser sessions. It must not directly read or proxy tenant message data.

A tenant runtime must be provisioned from a fixed server-side account identifier. Browser input must never choose filesystem paths, ports, database names, connector URLs, or process arguments. Runtime paths must be resolved through an allowlisted registry.

## Security requirements

- Passwords must use a modern password-hashing algorithm with per-account salts.
- Invitation, session, and CSRF tokens must be cryptographically random; store only token hashes where practical.
- Invitations must be single-use, expire, and be issued only by an active administrator.
- Session cookies must be HttpOnly, Secure on HTTPS, SameSite=Lax or stricter, and appropriately scoped.
- Mutating browser requests must enforce Origin and CSRF protections.
- Authentication and invitation redemption must be rate-limited.
- Revocation must invalidate sessions and terminate or disable the associated runtime.
- Errors must not disclose whether an account exists.
- Never log passwords, invitation tokens, session cookies, CSRF tokens, QR codes, WhatsApp API tokens, or message content.

## Prototype status

The repository contains an experimental gateway, account persistence, invitation and authentication flows, workspace proxying, and tenant process-management code.

Automated tests cover portions of the account and gateway behavior. Passing unit or integration tests does not prove complete tenant isolation or safe operation under real host failures. The prototype has not been certified for production use and has not passed a complete independent security review.

The existing owner installation must not be migrated or modified as part of future tenant provisioning without a tested backup, migration, and rollback plan.

## Release gates

Multi-user support must remain unsupported until all of the following are demonstrated:

1. An independent threat model and security review are complete.
2. Every dashboard, gateway, connector, media, and account route is tested for cross-tenant access.
3. Separate databases, media, auth directories, tokens, ports, process environments, and logs are verified for at least two accounts.
4. A real second WhatsApp account is paired and exercised end to end.
5. Host crash, gateway restart, connector restart, and duplicate-process recovery are tested.
6. Account invitation, expiry, revocation, and data deletion behavior are documented and tested.
7. Backup and restore are verified without cross-account data leakage.
8. Deployment documentation and the privacy model are reviewed before any public exposure.

Until then, keep ports 8080, 8780, 8765, and any dynamically allocated tenant ports private. Do not put message databases, session credentials, or tokens in Cloudflare Pages or any public static hosting.
