# CONVOMITRA remote access deployment

This deployment keeps the Python dashboard, WhatsApp connector, SQLite databases, and linked-device session on the Parrot OS machine.

## Architecture

- `deploy/status-page/`: static public status page, deployed to Cloudflare Pages.
- `deploy/status-monitor/`: Cloudflare Worker that checks the public health endpoint once per minute and stores only online/offline state in Workers KV.
- Tailscale Funnel: stable HTTPS route to the local Python dashboard.
- Parrot OS: continues to host the dashboard and WhatsApp connector.

The public status page never receives WhatsApp data, message history, connector tokens, or database contents.

## Authentication status and security gate

The application now serves a public landing page at `/`, authentication at `/login` and `/signup`, and the private workspace at `/dashboard`. The landing page is visible without an account; only the workspace and its data APIs require administrator authentication. Successful email or Google sign-in redirects to `/dashboard`.

The application also contains server-side authentication routes:

- Google sign-in uses OAuth 2.0 / OpenID Connect. The ID token is checked against Google's tokeninfo endpoint, including audience, issuer, expiry, verified email, and nonce.
- Email/password signup uses scrypt password hashing and a one-hour email-verification link sent through configured SMTP.
- Sessions use random opaque tokens stored as hashes in SQLite and HttpOnly, SameSite=Lax cookies. Secure cookies are enabled by default.
- Dashboard pages and data APIs require an authenticated administrator session. Login attempts are throttled. State-changing browser requests require a same-origin Origin header.
- The internal `/api/inbound` connector callback remains protected by its bearer token. The public `/public-status` endpoint returns only a fixed service name and online marker.

**Do not enable Tailscale Funnel yet.** The code has not been installed on the Parrot machine or tested end-to-end. Also, ordinary registered users are deliberately denied access to the current single-owner WhatsApp workspace. Do not remove this restriction until per-user data isolation and authorization have been implemented; otherwise one account could see another account's private WhatsApp data.

### Required environment configuration

Set these values in the dashboard service environment, not in Git:

- `CONVOMITRA_ADMIN_EMAIL`: the exact email address that should receive administrator access.
- `CONVOMITRA_PUBLIC_BASE_URL`: the final HTTPS dashboard origin.
- `CONVOMITRA_COOKIE_SECURE=true`: keep enabled for HTTPS deployment.
- `CONVOMITRA_SMTP_HOST`, `CONVOMITRA_SMTP_PORT` (usually 587), `CONVOMITRA_SMTP_FROM`, `CONVOMITRA_SMTP_USER`, and `CONVOMITRA_SMTP_PASSWORD`: outbound mail settings for verification links.
- `CONVOMITRA_GOOGLE_CLIENT_ID`, `CONVOMITRA_GOOGLE_CLIENT_SECRET`, and `CONVOMITRA_GOOGLE_REDIRECT_URI`: Google OAuth web-client credentials. The redirect URI must be exactly `https://YOUR-DASHBOARD-HOST/auth/google/callback`.

In Google Cloud Console, create an OAuth client of type **Web application**, add the exact HTTPS callback URL above as an authorized redirect URI, and configure the consent screen. Do not commit the client secret. Google sign-in will remain unavailable until these values are configured.

Email signup remains unavailable until SMTP is configured. This is intentional: accounts must not be activated without a delivered verification link. Password recovery is not yet implemented.

For local HTTP-only testing, set `CONVOMITRA_COOKIE_SECURE=false` only on the local machine and never use that setting for Funnel/public HTTPS access.

## 1. Deploy the status page

1. Sign in to Cloudflare and open **Workers & Pages**.
2. Create a Pages project and connect the `subircodz/convomitra` GitHub repository.
3. Select branch `feature/history-learning-dashboard`.
4. Set the root directory to `deploy/status-page`.
5. Leave the build command empty and set the output directory to `.`.
6. Deploy. Cloudflare will assign a `*.pages.dev` address.

The page calls a Pages Function at `/api/status`, so the status API stays on the same `pages.dev` hostname. In the Pages project settings, add a KV namespace binding named `STATUS_KV` pointing to the same namespace used by the scheduled Worker. Also add the `DASHBOARD_URL` environment variable. Set it to the full secure workspace URL ending in `/dashboard` (not the site root, which is the public landing page). The function returns only the stored status, timestamp, and dashboard URL when online.

## 2. Create the status monitor

1. In Cloudflare Workers & Pages, create a KV namespace named `CONVOMITRA_STATUS`.
2. Copy its namespace ID into `deploy/status-monitor/wrangler.toml`, replacing the placeholder.
3. Deploy the Worker from `deploy/status-monitor` using Wrangler or the Cloudflare dashboard.
4. In the Pages project, open Settings > Functions and bind the same KV namespace as `STATUS_KV`. Add `DASHBOARD_URL` as a Pages environment variable. Redeploy the Pages project after changing bindings.
5. Add the Worker variables:
   - `ORIGIN_HEALTH_URL`: the eventual Tailscale Funnel URL ending in `/public-status`.
   - `DASHBOARD_URL`: the eventual Tailscale Funnel workspace URL, including the `/dashboard` path.
6. Enable the one-minute Cron Trigger. The Worker stores only `online` or `offline` plus the check time.

Until the authenticated dashboard and Funnel are ready, the status should remain unknown/offline. Do not point this monitor at the unauthenticated dashboard.

## 3. Tailscale

Install Tailscale on Parrot OS, sign in to the same account, enable MagicDNS and HTTPS certificates, and enable Funnel in the tailnet policy. Keep the device hostname and tailnet stable to preserve the URL.

The final Funnel URL can only be recorded after Tailscale is installed and the device is enrolled. Funnel supports the tailnet's `*.ts.net` name and public HTTPS ports 443, 8443, or 10000.

## 4. Final security requirements before launch

- Configure the exact administrator email and provider credentials in the service environment.
- Configure SMTP and Google OAuth redirect URIs; verify signup, email verification, Google sign-in, logout, and session expiry end-to-end.
- Add password reset before treating email/password accounts as production-ready.
- Run automated tests for unauthenticated access to every dashboard API route and verify they return 401/403.
- Test CSRF rejection, invalid/expired OAuth state, invalid/expired verification links, login throttling, and cookie flags.
- Keep connector API bound to loopback and never publish port 8765.
- Do not expose secrets in status responses or logs.
- Verify that the public status endpoint reveals no private data.

## 5. Start/stop behavior

The status page stays online on Cloudflare when Parrot OS is off. The monitor then reports the local origin as offline and the page displays:

> The server may be switched off. Please contact Subir to turn on the server and restore access.

When Parrot OS is on and the dashboard is running, the monitor marks the service online. The dashboard link is shown only after a successful health check.

## Important operational note

Tailscale Funnel is public internet access. HTTPS protects transport, not the dashboard from unauthorized visitors. Keep Funnel disabled until the security requirements above are complete and tested.
