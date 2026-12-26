> **Not part of the supported release:** The current CONVOMITRA setup is single-owner and local. This gateway guide documents experimental multi-user work for a later phase. Do not follow these steps, expose the gateway, or invite other accounts until multi-user support is explicitly released and its security checks are complete.

# CONVOMITRA gateway setup

The invite-only gateway is included in the `main` branch. It is an
experimental multi-user layer and does not replace the existing WhatsApp
connector service or alter its saved automation settings.

## Current deployment shape

- Port 8080: the gateway, bound to loopback and reached through the Cloudflare
  Pages Worker and a temporary Cloudflare Quick Tunnel.
- Port 8780: the owner's existing dashboard, loopback only.
- Port 8765: the owner's existing WhatsApp connector, loopback only.
- Each invited account is intended to have its own application database,
  connector database, media directory, Baileys auth directory, API token,
  dashboard process, and connector process.
- Account and tenant files live below `~/.local/share/convomitra`.

Do not expose ports 8780, 8765, or any dynamically allocated tenant port.

## Recommended: one-run local gateway setup

The repository includes `scripts/setup_gateway_local.sh` for the owner's existing
single-host installation. It creates the private gateway environment file,
generates two independent 256-bit secrets, adds the dashboard proxy settings
to the existing root `.env` without replacing other entries, installs the
gateway user service, restarts the existing dashboard so it reads the new
token, and starts the gateway.

Run this on the Parrot machine:

```bash
cd ~/convomitra
git switch main
git pull --ff-only origin main
chmod 700 scripts/setup_gateway_local.sh
./scripts/setup_gateway_local.sh
```

The script asks for an administrator username and a unique password without
printing the password. Review its summary and type `YES` to proceed. It
refuses to overwrite an existing `.gateway.env`, requires the existing
dashboard service to be active, and requires a clean `main` working tree.
It does not stop or restart the WhatsApp connector and does not edit WhatsApp
session files, databases, or message history. It does restart the owner
dashboard, so the dashboard may be unavailable briefly.

If the script stops with an error, do not repeatedly rerun it. Check the
specific service status and logs first. If it reports that it has already
created `.gateway.env`, preserve that file and troubleshoot the existing
configuration rather than deleting it.

After the script succeeds, continue at **Configure email verification**
below if you want invited members to use email OTP. SMTP is required for
member registration and OTP sign-in. Then continue with the Cloudflare Pages
deployment and tunnel steps. The script does not log in to Cloudflare or
publish the public portal.

## 1. Confirm the repository and dependencies

Use the `main` branch:

```bash
cd ~/convomitra
git switch main
git pull --ff-only origin main
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

The connector dependencies are pinned in `whatsapp-connector/package-lock.json`.
On a fresh installation, install them with `npm ci` before starting the
connector service. **Do not run `npm ci` in the active connector directory
while the existing WhatsApp service is running**, because it removes and
recreates `node_modules`. If the existing service is active and dependencies
are already installed, use `npm run typecheck` without reinstalling them.

```bash
cd whatsapp-connector
npm run typecheck
cd ..
```

Do not start a second `npm start` process. Keep the existing connector under
its current systemd user service.

## 2. Prepare private gateway settings

Create a private environment file:

```bash
cd ~/convomitra
touch .gateway.env
chmod 600 .gateway.env
nano .gateway.env
```

Add the bootstrap administrator values (used only the first time the gateway
database is created), plus two independently generated secrets:

```dotenv
CONVOMITRA_BOOTSTRAP_USERNAME=choose-an-admin-username
CONVOMITRA_BOOTSTRAP_PASSWORD=use-a-unique-password-of-at-least-12-characters
CONVOMITRA_GATEWAY_PORT=8080
CONVOMITRA_COOKIE_SECURE=true
CONVOMITRA_EDGE_PROXY_SECRET=paste-a-64-character-random-hex-secret-here
CONVOMITRA_GATEWAY_PROXY_TOKEN=paste-a-second-64-character-random-hex-secret-here
```

Generate both secrets independently with `openssl rand -hex 32`. Use the
first secret for `CONVOMITRA_EDGE_PROXY_SECRET` and the Cloudflare Pages
`PROXY_SECRET`. Use the second gateway proxy token in both `.gateway.env`
and the existing owner dashboard `.env`. In the owner dashboard `.env`,
also set:

```dotenv
CONVOMITRA_GATEWAY_PROXY_MODE=true
CONVOMITRA_GATEWAY_PROXY_TOKEN=the-same-gateway-proxy-token
```

The gateway proxy token is required for the gateway to reach the owner
dashboard and isolated member dashboards. Never expose it to browser code or
commit it. The gateway creates a private OTP pepper at
`~/.local/share/convomitra/gateway/otp-pepper`. Back it up securely. Do not
delete it after accounts have been created.

After the first successful administrator bootstrap, remove
`CONVOMITRA_BOOTSTRAP_PASSWORD` from the environment file. The stored
administrator account remains.

Before continuing, verify that Git ignores the private files:

```bash
git check-ignore -v .gateway.env .env .data/probe whatsapp-connector/.data/probe
```

Each path should be reported as ignored. Do not use `git add -f` on secrets
or runtime data.

## 3. Configure email verification

Email OTP is required when invited members register and when they sign in.
Configure an SMTP account. For Gmail, use an app password, not your normal
Google password. Keep every value in `.gateway.env`:

```dotenv
CONVOMITRA_SMTP_HOST=smtp.gmail.com
CONVOMITRA_SMTP_PORT=465
CONVOMITRA_SMTP_SECURITY=ssl
CONVOMITRA_SMTP_USERNAME=your-sending-address@gmail.com
CONVOMITRA_SMTP_PASSWORD=your-gmail-app-password
CONVOMITRA_SMTP_FROM=your-sending-address@gmail.com
```

Without SMTP configuration, member registration and OTP sign-in fail closed.
The initial administrator can still sign in with the bootstrap password and
link a verified email later from the admin page.

## Dashboard password recovery

The local owner dashboard includes a one-time email reset link. It is valid for 20 minutes, can be used once, and revokes existing dashboard sessions after the password changes. The response is deliberately the same whether or not an account exists for the supplied email address.

The dashboard reads SMTP settings from the project `.env` first and then from the private `.gateway.env`. It accepts the existing gateway SMTP names, including `CONVOMITRA_SMTP_USERNAME`. Ensure the SMTP sender is allowed to send mail. The reset link defaults to `http://localhost:8780/reset-password`, which is intended to be opened on the same computer as the dashboard. If the dashboard is reached through a trusted HTTPS hostname instead, set `CONVOMITRA_DASHBOARD_RESET_BASE_URL` to that HTTPS base URL.

## 4. Optional Google sign-in

Deploy the included Cloudflare Pages portal first. It uses the free, stable
`pages.dev` hostname, so no purchased domain is required. Create a Google
OAuth 2.0 Web application client and configure its exact authorized redirect
URI as:

`https://convomitra-portal.pages.dev/auth/google/callback`

Then add the following to the gateway environment:

```dotenv
CONVOMITRA_PUBLIC_BASE_URL=https://convomitra-portal.pages.dev
CONVOMITRA_GOOGLE_CLIENT_ID=your-client-id
CONVOMITRA_GOOGLE_CLIENT_SECRET=your-client-secret
```

The administrator must first verify and link an email in the admin page for gateway-portal Google sign-in.

The local owner dashboard at `http://localhost:8780` uses a separate callback with the same OAuth client. Add this additional authorized redirect URI in the Google Cloud Console:

`http://localhost:8780/auth/google/callback`

The dashboard reads the Google client ID and secret from the project `.env` or, if absent there, from the private `.gateway.env`. Its callback defaults to the URI above. If you use another local dashboard port, set `CONVOMITRA_GOOGLE_DASHBOARD_REDIRECT_URI` to the exact URI registered in Google Cloud Console. Open the dashboard using `http://localhost:8780`; requests made through `127.0.0.1` are redirected to the matching `localhost` host before Google sign-in.

The local dashboard can create or link its own email account after Google verifies the email. The configured `CONVOMITRA_ADMIN_EMAIL` determines whether that dashboard account receives the admin role. This is separate from the gateway's invite-only account store.
Members link their Google sign-in to the verified email used during invite
registration. Google sign-in never creates an account without an invitation.

Cloudflare Quick Tunnels use a random hostname. Google requires an exact
redirect URI, so Quick Tunnel URLs are not suitable for persistent Google
SSO. Email OTP can work with a Quick Tunnel; Google SSO requires the stable
Pages hostname and matching callback configuration.

## 5. Install the user services

Review the service files in `deploy/systemd`. Install them:

```bash
mkdir -p ~/.config/systemd/user
cp deploy/systemd/convomitra-dashboard.service ~/.config/systemd/user/
cp deploy/systemd/convomitra-gateway.service ~/.config/systemd/user/
systemctl --user daemon-reload
```

Before starting the dashboard service, ensure no manually launched dashboard
already owns port 8780:

```bash
ss -ltnp | grep ':8780'
```

If a manual dashboard process is running, stop that process first. Do not stop
or restart the WhatsApp connector as part of this step.

Start the owner dashboard and gateway only after reviewing their environment
files and confirming the existing dashboard process will not conflict:

```bash
systemctl --user enable --now convomitra-dashboard.service
systemctl --user enable --now convomitra-gateway.service
systemctl --user status convomitra-dashboard.service convomitra-gateway.service
```

The gateway is available locally at `http://127.0.0.1:8080`. Only the gateway
should be exposed through a tunnel.

## 6. Deploy the free Cloudflare Pages portal

The static portal stays online even when the Parrot machine is turned off.
The Pages Worker proxies authentication and workspace requests to the local
gateway. The Pages site is the stable public address; the Quick Tunnel is the
temporary path back to Parrot.

Create the Pages project from `cloudflare/pages`. If the project name
`convomitra-portal` is already taken, choose another unique name and update
the Pages URL and Google redirect URI accordingly:

```bash
cd ~/convomitra/cloudflare/pages
npx wrangler login
npx wrangler pages project create convomitra-portal
npx wrangler pages secret put PROXY_SECRET --project-name convomitra-portal
npx wrangler pages deploy public --project-name convomitra-portal
```

When prompted for `PROXY_SECRET`, enter exactly the same value configured as
`CONVOMITRA_EDGE_PROXY_SECRET` in `.gateway.env`. Never put this secret in
public HTML or commit it.

## 7. Connect the Pages portal to the Parrot host

Only after the local gateway security checks pass, start a free temporary
Cloudflare Quick Tunnel:

```bash
cloudflared tunnel --url http://127.0.0.1:8080
```

Copy the HTTPS URL printed by `cloudflared`, then configure it as the Pages
project's `BACKEND_ORIGIN` secret:

```bash
npx wrangler pages secret put BACKEND_ORIGIN --project-name convomitra-portal
```

Enter the Quick Tunnel URL without a trailing slash, for example
`https://random-words.trycloudflare.com`. The Quick Tunnel hostname changes
when restarted, so update this secret whenever a new Quick Tunnel is started.
The public Pages URL remains stable.

Keep the Parrot machine, internet connection, gateway, owner dashboard, owner
connector, and tunnel running whenever you want the workspace to be usable.
When Parrot is offline, the Pages portal remains available but the workspace
returns the offline message:

> CONVOMITRA is currently offline. Please contact Subir to turn on the server.

## 8. First account and invitations

1. Sign in with the bootstrap administrator username and password.
2. Link and verify an email if Google sign-in is configured.
3. Create an invitation in the admin screen and copy its token once.
4. Send the token privately to one trusted person.
5. The invitee verifies their email, redeems the invitation, and chooses a
   username and password.
6. The invitee signs in and pairs their own WhatsApp account using the QR code
   shown in their isolated dashboard.

The initial limit is four accounts total: one administrator and three invited
members. Disabling a member revokes their sessions and stops their managed
runtime. Their private tenant files are retained; disabling does not delete
WhatsApp history or credentials.

## 9. Verification before inviting anyone

Run the gateway-specific automated checks:

```bash
source .venv/bin/activate
ruff check --ignore E501 src/convomitra/core/accounts.py src/convomitra/core/email_otp.py src/convomitra/config.py src/convomitra/gateway.py tests/test_accounts.py tests/test_email_otp.py tests/test_gateway.py
pytest -q tests/test_accounts.py tests/test_email_otp.py tests/test_gateway.py
```

Then verify on the actual Parrot host:

- The administrator sees only the existing owner workspace.
- Two test invitations create two different tenant directories and connector
  ports.
- Each invitee sees only their own QR pairing state, contacts, messages,
  settings, media, and contact profiles.
- A disabled member cannot sign in and their runtime stops.
- The owner's schedule, mode, contact approvals, outbound-dispatch setting,
  and existing WhatsApp session remain unchanged.
- A host or tunnel outage displays the offline message.
- Gateway restart does not leave duplicate connector processes or corrupt
  tenant sessions.

The automated suite does not perform real WhatsApp pairing or prove every
cross-tenant API path end to end. Do not invite real users or treat this as
production-ready until the host-level checks pass.
