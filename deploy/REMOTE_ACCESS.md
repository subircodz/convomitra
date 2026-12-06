# CONVOMITRA remote access deployment

This deployment keeps the Python dashboard, WhatsApp connector, SQLite databases, and linked-device session on the Parrot OS machine.

## Architecture

- `deploy/status-page/`: static public status page, deployed to Cloudflare Pages.
- `deploy/status-monitor/`: Cloudflare Worker that checks the public health endpoint once per minute and stores only online/offline state in Workers KV.
- Tailscale Funnel: stable HTTPS route to the local Python dashboard.
- Parrot OS: continues to host the dashboard and WhatsApp connector.

The public status page never receives WhatsApp data, message history, connector tokens, or database contents.

## Security gate: do not enable Funnel yet

The current dashboard is local-only but does not have general user authentication. Several API routes can read private contact/profile information or change settings. Tailscale Funnel makes a service publicly reachable; it is not a visitor login system.

**Do not run `tailscale funnel` against port 8780 until application authentication and API authorization have been implemented and tested.** The `/public-status` endpoint intentionally returns only a fixed service name and online marker. It does not prove that the dashboard is safe to expose.

## 1. Deploy the status page

1. Sign in to Cloudflare and open **Workers & Pages**.
2. Create a Pages project and connect the `subircodz/convomitra` GitHub repository.
3. Select branch `feature/history-learning-dashboard`.
4. Set the root directory to `deploy/status-page`.
5. Leave the build command empty and set the output directory to `.`.
6. Deploy. Cloudflare will assign a `*.pages.dev` address.

The page calls a Pages Function at `/api/status`, so the status API stays on the same `pages.dev` hostname. In the Pages project settings, add a KV namespace binding named `STATUS_KV` pointing to the same namespace used by the scheduled Worker. Also add the `DASHBOARD_URL` environment variable. The function returns only the stored status, timestamp, and dashboard URL when online.

## 2. Create the status monitor

1. In Cloudflare Workers & Pages, create a KV namespace named `CONVOMITRA_STATUS`.
2. Copy its namespace ID into `deploy/status-monitor/wrangler.toml`, replacing the placeholder.
3. Deploy the Worker from `deploy/status-monitor` using Wrangler or the Cloudflare dashboard.
4. In the Pages project, open Settings > Functions and bind the same KV namespace as `STATUS_KV`. Add `DASHBOARD_URL` as a Pages environment variable. Redeploy the Pages project after changing bindings.
5. Add the Worker variables:
   - `ORIGIN_HEALTH_URL`: the eventual Tailscale Funnel URL ending in `/public-status`.
   - `DASHBOARD_URL`: the eventual Tailscale Funnel dashboard URL.
6. Enable the one-minute Cron Trigger. The Worker stores only `online` or `offline` plus the check time.

Until the authenticated dashboard and Funnel are ready, the status should remain unknown/offline. Do not point this monitor at the unauthenticated dashboard.

## 3. Tailscale

Install Tailscale on Parrot OS, sign in to the same account, enable MagicDNS and HTTPS certificates, and enable Funnel in the tailnet policy. Keep the device hostname and tailnet stable to preserve the URL.

The final Funnel URL can only be recorded after Tailscale is installed and the device is enrolled. Funnel supports the tailnet's `*.ts.net` name and public HTTPS ports 443, 8443, or 10000.

## 4. Final security requirements before launch

- Implement email OTP and/or Google OAuth login with a strict owner email allowlist.
- Protect every dashboard page and every `/api/*` route, not just the HTML page.
- Protect state-changing requests against CSRF and validate request origins.
- Use secure, HttpOnly, SameSite cookies and rotate session IDs after login.
- Rate-limit OTP requests and verification attempts; expire OTPs and store only a keyed hash.
- Keep connector API bound to loopback and never publish port 8765.
- Do not expose secrets in status responses or logs.
- Test unauthenticated requests to every dashboard API route and verify they return 401/403.
- Verify that the public status endpoint reveals no private data.

## 5. Start/stop behavior

The status page stays online on Cloudflare when Parrot OS is off. The monitor then reports the local origin as offline and the page displays:

> The server may be switched off. Please contact Subir to turn on the server and restore access.

When Parrot OS is on and the dashboard is running, the monitor marks the service online. The dashboard link is shown only after a successful health check.

## Important operational note

Tailscale Funnel is public internet access. HTTPS protects transport, not the dashboard from unauthorized visitors. Keep Funnel disabled until the security requirements above are complete and tested.
