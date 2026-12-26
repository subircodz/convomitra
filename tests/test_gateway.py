from __future__ import annotations

import importlib
import sys


def _gateway(tmp_path, monkeypatch):
    monkeypatch.setenv("CONVOMITRA_GATEWAY_DATA", str(tmp_path / "gateway"))
    monkeypatch.setenv("CONVOMITRA_TENANTS_DIR", str(tmp_path / "tenants"))
    monkeypatch.setenv("CONVOMITRA_OTP_PEPPER", "test-only-pepper-" + "x" * 48)
    monkeypatch.setenv("CONVOMITRA_COOKIE_SECURE", "false")
    monkeypatch.setenv("CONVOMITRA_EDGE_PROXY_SECRET", "test-edge-secret-" + "x" * 48)
    sys.modules.pop("convomitra.gateway", None)
    return importlib.import_module("convomitra.gateway")


def test_identity_store_links_verified_email(tmp_path, monkeypatch):
    gateway = _gateway(tmp_path, monkeypatch)
    store = gateway.IdentityStore(tmp_path / "identity.sqlite3")
    store.add_pending("pending-1", "person@example.com")
    assert store.pending("pending-1") == "person@example.com"
    assert store.finish_pending("pending-1", "account-1") == "person@example.com"
    assert store.pending("pending-1") is None
    assert store.email_for("account-1") == "person@example.com"
    assert store.account_for_email("PERSON@example.com") == "account-1"


def test_identity_email_is_unique(tmp_path, monkeypatch):
    gateway = _gateway(tmp_path, monkeypatch)
    store = gateway.IdentityStore(tmp_path / "identity.sqlite3")
    store.link_verified("account-1", "person@example.com")
    try:
        store.link_verified("account-2", "person@example.com")
    except Exception as exc:
        assert "UNIQUE" in str(exc)
    else:
        raise AssertionError("A verified email must belong to only one account.")


def test_rate_limit_rejects_after_limit(tmp_path, monkeypatch):
    gateway = _gateway(tmp_path, monkeypatch)
    key = "unit-test-" + __import__("secrets").token_hex(8)
    assert all(gateway._rate_limit(key, maximum=2) for _ in range(2))
    assert not gateway._rate_limit(key, maximum=2)


def test_invited_accounts_get_separate_runtime_roots_and_ports(tmp_path, monkeypatch):
    gateway = _gateway(tmp_path, monkeypatch)
    monkeypatch.setattr(gateway, "TENANTS_ROOT", tmp_path / "isolated-tenants")
    first = gateway.TenantRuntime("account-alpha")
    second = gateway.TenantRuntime("account-beta")
    assert first.root != second.root
    assert first.app_db != second.app_db
    assert first.connector_dir != second.connector_dir
    assert first.dashboard_port != second.dashboard_port
    assert first.connector_port != second.connector_port
    assert len(first.proxy_token) >= 32
    assert len(second.proxy_token) >= 32
    assert first.proxy_token != second.proxy_token


def test_tenant_dashboard_proxy_requires_its_private_token(monkeypatch):
    from types import SimpleNamespace

    from convomitra import dashboard

    token = "tenant-proxy-secret-" + "x" * 40
    monkeypatch.setattr(dashboard, "GATEWAY_PROXY_MODE", True)
    monkeypatch.setattr(dashboard, "GATEWAY_PROXY_TOKEN", token)
    valid = SimpleNamespace(headers={"X-Convomitra-Gateway-Token": token})
    invalid = SimpleNamespace(headers={"X-Convomitra-Gateway-Token": "wrong"})
    assert dashboard._gateway_proxy_allowed(valid)
    assert not dashboard._gateway_proxy_allowed(invalid)
    assert dashboard.DashboardHandler._require_admin(valid)["role"] == "admin"
    denied = []
    invalid._json = lambda status, payload: denied.append((status, payload))
    assert dashboard.DashboardHandler._require_admin(invalid) is None
    assert denied[0][0] == 403

def test_child_environment_does_not_inherit_api_secrets(tmp_path, monkeypatch):
    gateway = _gateway(tmp_path, monkeypatch)
    monkeypatch.setenv("NVIDIA_API_KEY", "must-not-leak")
    monkeypatch.setenv("CONVOMITRA_SMTP_PASSWORD", "must-not-leak")
    child = gateway._base_environment()
    assert "NVIDIA_API_KEY" not in child
    assert "CONVOMITRA_SMTP_PASSWORD" not in child


def test_gateway_requires_session_and_csrf_for_invites(tmp_path, monkeypatch):
    import http.cookiejar
    import json
    import threading
    import urllib.error
    import urllib.request
    from http.server import ThreadingHTTPServer

    gateway = _gateway(tmp_path, monkeypatch)
    admin = gateway.ACCOUNTS.bootstrap_admin("admin-user", "a-long-test-password-123")
    server = ThreadingHTTPServer(("127.0.0.1", 0), gateway.GatewayHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    cookie_jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookie_jar))
    opener.addheaders = [("X-Convomitra-Proxy-Token", gateway.EDGE_PROXY_SECRET)]
    try:
        for path in ("/api/overview", "/app"):
            try:
                opener.open(base + path, timeout=3)
            except urllib.error.HTTPError as exc:
                assert exc.code == 401
            else:
                raise AssertionError("Unauthenticated requests must be rejected.")

        login = urllib.request.Request(
            base + "/api/login",
            data=json.dumps({
                "username": admin["username"],
                "password": "a-long-test-password-123",
            }).encode(),
            headers={"Content-Type": "application/json", "Origin": base},
            method="POST",
        )
        with opener.open(login, timeout=3) as response:
            assert response.status == 200

        no_csrf = urllib.request.Request(
            base + "/api/invitations",
            data=b"{}",
            headers={"Content-Type": "application/json", "Origin": base},
            method="POST",
        )
        try:
            opener.open(no_csrf, timeout=3)
        except urllib.error.HTTPError as exc:
            assert exc.code == 403
        else:
            raise AssertionError("Mutating requests must require CSRF.")

        csrf_cookie = next(cookie.value for cookie in cookie_jar if cookie.name == "convomitra_csrf")
        invite = urllib.request.Request(
            base + "/api/invitations",
            data=b'{"expires_in_seconds":3600}',
            headers={
                "Content-Type": "application/json",
                "Origin": base,
                "X-CSRF-Token": csrf_cookie,
            },
            method="POST",
        )
        with opener.open(invite, timeout=3) as response:
            result = json.loads(response.read())
            assert response.status == 201
            assert result["token"]

        revoke = urllib.request.Request(
            base + "/api/invitations/revoke",
            data=json.dumps({"token": result["token"]}).encode(),
            headers={
                "Content-Type": "application/json",
                "Origin": base,
                "X-CSRF-Token": csrf_cookie,
            },
            method="POST",
        )
        with opener.open(revoke, timeout=3) as response:
            assert json.loads(response.read()) == {"revoked": True}

        logout = urllib.request.Request(
            base + "/api/logout",
            data=b"{}",
            headers={
                "Content-Type": "application/json",
                "Origin": base,
                "X-CSRF-Token": csrf_cookie,
            },
            method="POST",
        )
        with opener.open(logout, timeout=3) as response:
            assert response.status == 204
        try:
            opener.open(base + "/api/accounts", timeout=3)
        except urllib.error.HTTPError as exc:
            assert exc.code == 401
        else:
            raise AssertionError("A logged-out session must no longer be valid.")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def test_edge_proxy_secret_and_forwarded_origin(tmp_path, monkeypatch):
    from types import SimpleNamespace

    gateway = _gateway(tmp_path, monkeypatch)
    secret = "edge-secret-" + "x" * 48
    monkeypatch.setattr(gateway, "EDGE_PROXY_SECRET", secret)
    handler = SimpleNamespace(headers={
        "X-Convomitra-Proxy-Token": secret,
        "X-Forwarded-Host": "convomitra-portal.pages.dev",
        "X-Forwarded-Proto": "https",
        "Host": "random.trycloudflare.com",
        "Origin": "https://convomitra-portal.pages.dev",
    })
    assert gateway._edge_allowed(handler)
    assert gateway._same_origin(handler)
    handler.headers["X-Convomitra-Proxy-Token"] = "wrong"
    assert not gateway._edge_allowed(handler)
    handler.headers["Origin"] = "https://attacker.example"
    assert not gateway._same_origin(handler)


def test_edge_proxy_rejects_missing_or_short_server_secret(tmp_path, monkeypatch):
    from types import SimpleNamespace

    gateway = _gateway(tmp_path, monkeypatch)
    handler = SimpleNamespace(headers={"X-Convomitra-Proxy-Token": "any-token"})
    monkeypatch.setattr(gateway, "EDGE_PROXY_SECRET", "")
    assert not gateway._edge_allowed(handler)
    monkeypatch.setattr(gateway, "EDGE_PROXY_SECRET", "too-short")
    assert not gateway._edge_allowed(handler)


def test_gateway_configuration_requires_edge_secret_without_public_url(tmp_path, monkeypatch):
    gateway = _gateway(tmp_path, monkeypatch)
    monkeypatch.setattr(gateway, "PUBLIC_BASE_URL", "")
    monkeypatch.setattr(gateway, "EDGE_PROXY_SECRET", "")
    try:
        gateway._validate_configuration()
    except RuntimeError as exc:
        assert "CONVOMITRA_EDGE_PROXY_SECRET" in str(exc)
    else:
        raise AssertionError("Gateway startup must reject a missing edge proxy secret.")

    monkeypatch.setattr(gateway, "EDGE_PROXY_SECRET", "valid-edge-secret-" + "x" * 40)
    gateway._validate_configuration()
