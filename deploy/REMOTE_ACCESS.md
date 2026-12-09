# CONVOMITRA remote access: current deployment

This is the current remote-access architecture for the `main` branch. The
canonical, step-by-step deployment instructions are in
[Gateway setup](../docs/GATEWAY_SETUP.md). Keep that guide as the single source
of truth for setup commands and environment variables.

## Supported architecture

- **Cloudflare Pages** hosts the stable public portal on a free `pages.dev`
  hostname.
- The Pages Worker forwards authenticated application requests to the
  **CONVOMITRA gateway** using the private `PROXY_SECRET`.
- A **Cloudflare Quick Tunnel** provides temporary HTTPS connectivity from
  Cloudflare to the gateway on the Parrot machine.
- The gateway listens on `127.0.0.1:8080`.
- The existing owner dashboard (`127.0.0.1:8780`) and WhatsApp connector
  (`127.0.0.1:8765`) remain private. Never expose those ports directly.
- The WhatsApp connector, its linked-device session, message history, and
  local databases remain on the Parrot machine.

The Pages portal can remain available while Parrot is off. The application
workspace cannot be used until Parrot, the gateway, the owner dashboard, the
connector, and the Quick Tunnel are running.

## Do not mix deployment guides

The older `deploy/status-page/` and `deploy/status-monitor/` files describe
a separate status-only prototype. They are not the current authenticated
workspace deployment and should not be combined with the gateway portal.

Do not follow old Tailscale Funnel instructions for this deployment. The
current route is Cloudflare Pages -> Cloudflare Worker -> Quick Tunnel ->
gateway. Do not expose ports 8780 or 8765, and do not point a public tunnel
directly at either service.

## Security gate

The gateway is experimental and is **not production-certified**. Passing CI
does not prove real-host security or tenant isolation. Before exposing it:

1. Follow [Gateway setup](../docs/GATEWAY_SETUP.md) and configure the gateway
   edge secret and proxy token privately.
2. Verify the Cloudflare Worker rejects requests without its proxy secret.
3. Test authentication, CSRF/origin validation, rate limits, session expiry,
   and offline behavior on the actual Parrot host.
4. Complete the two-account tenant-isolation and restart checks in
   [Multi-user architecture](../docs/MULTI_USER_ARCHITECTURE.md).
5. Confirm the owner's existing WhatsApp session, schedule, approvals, and
   outbound-dispatch settings remain unchanged.

Do not invite other people or enable public access until these checks pass.
Never commit `.env`, `.gateway.env`, `.data/`, SQLite databases, API tokens,
WhatsApp credentials, QR codes, or message history.
