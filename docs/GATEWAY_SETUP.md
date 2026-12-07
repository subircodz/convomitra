# CONVOMITRA gateway setup

This guide is for the invite-only gateway branch. It does not replace the
existing WhatsApp connector service or alter its saved automation settings.

## Current deployment shape

- Port 8080: the only public-facing CONVOMITRA gateway.
- Port 8780: the owner's existing dashboard, loopback only.
- Port 8765: the owner's existing WhatsApp connector, loopback only.
- Each invited account: its own application database, connector database,
  media directory, Baileys auth directory, API token, dashboard process and
  connector process. Member outbound dispatch is disabled by default.
- Account and tenant files live below `~/.local/share/convomitra`.

Do not expose ports 8780, 8765, or any dynamically allocated tenant port.

## 1. Install the branch

From the repository root:

```bash
git fetch origin
git checkout feature/invite-only-multitenant-foundation
git pull --ff-only origin feature/invite-only-multitenant-foundation
source .venv/bin/activate
python -m pip install -e ".[dev]"
cd whatsapp-connector
npm install
npm run typecheck
cd ..
```

Check that the existing owner connector is already managed by its current
systemd user service. Do not start a second `npm start` process.

## 2. Prepare private gateway settings

Create a private environment file:

```bash
cd ~/convomitra
touch .gateway.env
chmod 600 .gateway.env
nano .gateway.env
```

Add the bootstrap administrator values (used only the first time the gateway
database is created):

```dotenv
CONVOMITRA_BOOTSTRAP_USERNAME=choose-an-admin-username
CONVOMITRA_BOOTSTRAP_PASSWORD=use-a-unique-password-of-at-least-12-characters
CONVOMITRA_GATEWAY_PORT=8080
CONVOMITRA_COOKIE_SECURE=true
CONVOMITRA_EDGE_PROXY_SECRET=paste-a-64-character-random-hex-secret-here
CONVOMITRA_GATEWAY_PROXY_TOKEN=paste-a-second-64-character-random-hex-secret-here
```

Generate both secrets independently with `openssl rand -hex 32`. Use the edge
secret for `CONVOMITRA_EDGE_PROXY_SECRET` and the Cloudflare Pages
`PROXY_SECRET`. Use the gateway proxy token in both `.gateway.env` and the
existing owner dashboard `.env`. In the owner dashboard `.env`, also set:

```dotenv
CONVOMITRA_GATEWAY_PROXY_MODE=true
CONVOMITRA_GATEWAY_PROXY_TOKEN=the-same-gateway-proxy-token
```

The gateway proxy token is required for the gateway to reach the owner dashboard
and each isolated member dashboard. Never expose it to browser code or commit it.
The gateway creates a private OTP pepper at
`~/.local/share/convomitra/gateway/otp-pepper`. Back up that file securely.
Do not delete it after accounts have been created. After the first successful
administrator bootstrap, remove `CONVOMITRA_BOOTSTRAP_PASSWORD` from the env
file and restart the gateway; the stored administrator account remains.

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

## 4. Optional Google sign-in

Deploy the included Cloudflare Pages portal first. It uses the free, stable
`pages.dev` hostname, so no purchased domain is needed. Create a Google OAuth
2.0 Web application client and configure its exact authorized redirect URI as:

`https://convomitra-portal.pages.dev/auth/google/callback`

Then add:

```dotenv
CONVOMITRA_PUBLIC_BASE_URL=https://convomitra-portal.pages.dev
CONVOMITRA_GOOGLE_CLIENT_ID=your-client-id
CONVOMITRA_GOOGLE_CLIENT_SECRET=your-client-secret
```

The administrator must first verify and link an email in the admin page.
Members link their Google sign-in to the verified email used during invite
registration. Google sign-in never creates an account without an invitation.

Important: Cloudflare Quick Tunnels use a random hostname. Google requires an
exact redirect URI, so Quick Tunnel URLs are not suitable for persistent Google
SSO. Email OTP still works with a Quick Tunnel. A stable hostname is required
before enabling Google SSO.

## 5. Install the user services

Review the service files in `deploy/systemd`. Install them:

```bash
mkdir -p ~/.config/systemd/user
cp deploy/systemd/convomitra-dashboard.service ~/.config/systemd/user/
cp deploy/systemd/convomitra-gateway.service ~/.config/systemd/user/
systemctl --user daemon-reload
```

Before starting the dashboard service, ensure no manually launched dashboard
already owns port 8780. Check with:

```bash
ss -ltnp | grep ':8780'
```

If a manual dashboard process is running, stop that process first. Do not stop
or restart the WhatsApp connector as part of this step.

Start the owner dashboard and gateway:

```bash
systemctl --user enable --now convomitra-dashboard.service
systemctl --user enable --now convomitra-gateway.service
systemctl --user status convomitra-dashboard.service convomitra-gateway.service
```

The gateway is available locally at `http://127.0.0.1:8080`. Only the gateway
should be exposed through a tunnel.

## 6. Deploy the free Cloudflare Pages portal

The static portal stays online even when your Parrot machine is turned off.
The included Pages Worker securely proxies authentication and workspace
requests to your local gateway. The Pages site is the stable public address;
the Quick Tunnel is only the temporary path back to your Parrot machine.

Create the Pages project and deploy from the repository. If the project name
`convomitra-portal` is already taken, choose another unique name and update the
`pages.dev` URL in `CONVOMITRA_PUBLIC_BASE_URL` and the Google redirect URI:

```bash
cd ~/convomitra/cloudflare/pages
npx wrangler login
npx wrangler pages project create convomitra-portal
npx wrangler pages secret put PROXY_SECRET --project-name convomitra-portal
npx wrangler pages deploy public --project-name convomitra-portal
```

When prompted for `PROXY_SECRET`, enter exactly the same value configured as
`CONVOMITRA_EDGE_PROXY_SECRET` in `.gateway.env`. Never put this secret in
the public HTML or commit it. The Worker rejects requests without it.

## 7. Connect the Pages portal to the Parrot host

Start a free temporary Cloudflare Quick Tunnel:

```bash
cloudflared tunnel --url http://127.0.0.1:8080
```

Copy the HTTPS URL printed by cloudflared, then configure it as the Pages
project's `BACKEND_ORIGIN` secret:

```bash
npx wrangler pages secret put BACKEND_ORIGIN --project-name convomitra-portal
```

Enter the Quick Tunnel URL without a trailing slash, for example
`https://random-words.trycloudflare.com`. The Quick Tunnel hostname changes
when restarted, so update this secret whenever you start a new Quick Tunnel.
The public portal URL remains `https://convomitra-portal.pages.dev`.

Keep the Parrot machine, internet connection, gateway, owner dashboard, owner
connector and tunnel running whenever you want CONVOMITRA to be usable.

When the Parrot host is offline, Cloudflare Pages still serves the login page
and displays the requested message:

> CONVOMITRA is currently offline. Please contact Subir to turn on the server.

## 8. First account and invitations

1. Sign in with the bootstrap administrator username and password.
2. Link and verify an email if Google sign-in is configured.
3. Create an invitation in the admin screen and copy its token once.
4. Send the token privately to one trusted person.
5. The invitee verifies their email, redeems the invitation and chooses a
   username and password.
6. The invitee signs in and pairs their own WhatsApp account using the QR code
   shown in their isolated dashboard.

The initial limit is four accounts total: one administrator and three invited
members. Disabling a member revokes their sessions and stops their managed
runtime. Their private tenant files are retained; disabling does not delete
WhatsApp history or credentials. Per-member connector and dashboard logs are
kept privately in that user's tenant directory. Pairing QR output is not
written to those logs.

## 9. Verification before inviting anyone

Run the automated checks:

```bash
source .venv/bin/activate
ruff check --ignore E501 src/convomitra/core/accounts.py src/convomitra/core/email_otp.py src/convomitra/config.py src/convomitra/gateway.py tests/test_accounts.py tests/test_email_otp.py tests/test_gateway.py
pytest -q tests/test_accounts.py tests/test_email_otp.py tests/test_gateway.py
```

Then verify on the actual Parrot host:

- The admin sees only the existing owner workspace.
- Two test invitations create two different tenant directories and connector
  ports.
- Each invitee sees only their own QR pairing state, contacts, messages,
  settings, media and contact profiles.
- A disabled member cannot sign in and their runtime stops.
- The owner schedule, mode, contact approvals and existing WhatsApp session
  remain unchanged.
- A host or tunnel outage displays the offline message.
- Gateway restart does not leave duplicate connector processes or corrupt
  tenant sessions.

The automated suite does not perform real WhatsApp pairing or prove every
cross-tenant API path end to end. Do not invite real users until the host-level
checks above pass.
