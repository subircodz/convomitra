#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$HOME/convomitra"
GATEWAY_ENV="$ROOT/.gateway.env"
OWNER_ENV="$ROOT/.env"
SERVICE_DIR="$HOME/.config/systemd/user"
SERVICE_SRC="$ROOT/deploy/systemd/convomitra-gateway.service"
SERVICE_DST="$SERVICE_DIR/convomitra-gateway.service"

die() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }
info() { printf '\n==> %s\n' "$*"; }

[[ -d "$ROOT/.git" ]] || die "Expected repository at $ROOT."
cd "$ROOT"
[[ "$(git branch --show-current)" == "main" ]] || die "Switch to main first: git switch main"
[[ -z "$(git status --porcelain)" ]] || die "Working tree is not clean. Commit or stash your changes first."
[[ -x "$ROOT/.venv/bin/convomitra-gateway" ]] || die "Gateway executable missing. Run: .venv/bin/python -m pip install -e ."
[[ -x "$ROOT/.venv/bin/convomitra-dashboard" ]] || die "Dashboard executable missing."
[[ -f "$SERVICE_SRC" ]] || die "Gateway systemd service template is missing."
[[ -f "$OWNER_ENV" ]] || die "Root .env is missing. Refusing to create or replace it."
command -v openssl >/dev/null || die "openssl is required."
command -v systemctl >/dev/null || die "systemctl is required."

if [[ -e "$GATEWAY_ENV" ]]; then
  die "$GATEWAY_ENV already exists. This script will not overwrite an existing gateway configuration."
fi

if ! systemctl --user is-active --quiet convomitra-dashboard.service; then
  die "The existing owner dashboard service is not active. Resolve that first; this script will not guess how it is being run."
fi

if ss -ltn 2>/dev/null | grep -qE '127\.0\.0\.1:8080[[:space:]]'; then
  die "Port 8080 is already in use. Inspect it before continuing."
fi

printf '%s\n' "This setup will:"
printf '%s\n' " - Create a private .gateway.env with mode 600."
printf '%s\n' " - Add the gateway proxy settings to the existing root .env without replacing other settings."
printf '%s\n' " - Restart the owner dashboard so it loads the proxy token."
printf '%s\n' " - Install and start only the gateway user service."
printf '%s\n' " - NOT touch the WhatsApp connector, WhatsApp session, databases, or message history."
printf '\n'
read -r -p "Continue? Type YES: " confirm
[[ "$confirm" == "YES" ]] || die "Cancelled."

read -r -p "Choose gateway administrator username: " admin_user
[[ "$admin_user" =~ ^[A-Za-z0-9_.-]{3,32}$ ]] || die "Username must be 3-32 characters: letters, numbers, dot, underscore, hyphen."
read -r -s -p "Choose a unique gateway administrator password (minimum 12 characters): " admin_pass
printf '\n'
[[ "${#admin_pass}" -ge 12 ]] || die "Password must contain at least 12 characters."
read -r -s -p "Confirm password: " admin_pass_confirm
printf '\n'
[[ "$admin_pass" == "$admin_pass_confirm" ]] || die "Passwords do not match."

edge_secret="$(openssl rand -hex 32)"
proxy_token="$(openssl rand -hex 32)"

umask 077
tmp_gateway="$(mktemp "$ROOT/.gateway.env.tmp.XXXXXX")"
tmp_owner="$(mktemp "$ROOT/.env.tmp.XXXXXX")"
cleanup() {
  rm -f "${tmp_gateway:-}" "${tmp_owner:-}"
  unset admin_pass admin_pass_confirm edge_secret proxy_token
}
trap cleanup EXIT

cat > "$tmp_gateway" <<EOF
CONVOMITRA_BOOTSTRAP_USERNAME=$admin_user
CONVOMITRA_BOOTSTRAP_PASSWORD=$admin_pass
CONVOMITRA_GATEWAY_PORT=8080
CONVOMITRA_COOKIE_SECURE=true
CONVOMITRA_EDGE_PROXY_SECRET=$edge_secret
CONVOMITRA_GATEWAY_PROXY_TOKEN=$proxy_token
EOF
chmod 600 "$tmp_gateway"

python - "$OWNER_ENV" "$tmp_owner" "$proxy_token" <<'PY'
import pathlib
import sys

source, destination, token = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), sys.argv[3]
lines = source.read_text(encoding="utf-8").splitlines()
updates = {
    "CONVOMITRA_GATEWAY_PROXY_MODE": "true",
    "CONVOMITRA_GATEWAY_PROXY_TOKEN": token,
}
seen = set()
result = []
for line in lines:
    stripped = line.strip()
    key = stripped.split("=", 1)[0].removeprefix("export ").strip() if "=" in stripped else ""
    if key in updates:
        if key not in seen:
            result.append(f"{key}={updates[key]}")
            seen.add(key)
    else:
        result.append(line)
for key, value in updates.items():
    if key not in seen:
        result.append(f"{key}={value}")
destination.write_text("\n".join(result).rstrip() + "\n", encoding="utf-8")
PY
chmod --reference="$OWNER_ENV" "$tmp_owner" 2>/dev/null || chmod 600 "$tmp_owner"

# Publish both files only after both have been prepared successfully.
mv "$tmp_gateway" "$GATEWAY_ENV"
mv "$tmp_owner" "$OWNER_ENV"
chmod 600 "$GATEWAY_ENV"
chmod 600 "$OWNER_ENV"

mkdir -p "$SERVICE_DIR"
install -m 600 "$SERVICE_SRC" "$SERVICE_DST"
systemctl --user daemon-reload

info "Restarting the existing owner dashboard to load its private gateway token"
systemctl --user restart convomitra-dashboard.service

info "Starting the gateway service"
systemctl --user enable --now convomitra-gateway.service

sleep 2
if ! systemctl --user is-active --quiet convomitra-dashboard.service; then
  systemctl --user status --no-pager convomitra-dashboard.service || true
  die "Owner dashboard did not remain active. Gateway config is saved; inspect the dashboard before proceeding."
fi
if ! systemctl --user is-active --quiet convomitra-gateway.service; then
  systemctl --user status --no-pager convomitra-gateway.service || true
  die "Gateway did not start. Keep the generated secrets private and inspect the service logs."
fi

info "Checking gateway loopback response"
if ! curl --silent --show-error --max-time 4 http://127.0.0.1:8080/ -o /dev/null; then
  systemctl --user status --no-pager convomitra-gateway.service || true
  die "Gateway did not answer on 127.0.0.1:8080."
fi

info "Checking that private files are ignored by Git"
for private_file in .gateway.env .env; do\n  git check-ignore -q "$private_file" || die "Git ignore check failed for $private_file. Do not commit private files."\ndone

printf '\nSETUP COMPLETE\n'
printf '%s\n' "Gateway:  http://127.0.0.1:8080"
printf '%s\n' "Dashboard: systemctl --user status convomitra-dashboard.service"
printf '%s\n' "Gateway:   systemctl --user status convomitra-gateway.service"
printf '%s\n' "WhatsApp connector was not restarted."
printf '\n'
printf '%s\n' "IMPORTANT: The bootstrap password remains in .gateway.env only until the first admin account is created."
printf '%s\n' "After first successful admin login, remove the CONVOMITRA_BOOTSTRAP_PASSWORD line from .gateway.env and restart convomitra-gateway.service."
printf '%s\n' "The edge secret is in .gateway.env. Use its exact value as the Cloudflare Pages PROXY_SECRET. Never paste either secret into chat."
