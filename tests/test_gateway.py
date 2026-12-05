from __future__ import annotations

import importlib
import sys


def _gateway(tmp_path, monkeypatch):
    monkeypatch.setenv("CONVOMITRA_GATEWAY_DATA", str(tmp_path / "gateway"))
    monkeypatch.setenv("CONVOMITRA_TENANTS_DIR", str(tmp_path / "tenants"))
    monkeypatch.setenv("CONVOMITRA_OTP_PEPPER", "test-only-pepper-" + "x" * 48)
    monkeypatch.setenv("CONVOMITRA_COOKIE_SECURE", "false")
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


def test_child_environment_does_not_inherit_api_secrets(tmp_path, monkeypatch):
    gateway = _gateway(tmp_path, monkeypatch)
    monkeypatch.setenv("NVIDIA_API_KEY", "must-not-leak")
    monkeypatch.setenv("CONVOMITRA_SMTP_PASSWORD", "must-not-leak")
    child = gateway._base_environment()
    assert "NVIDIA_API_KEY" not in child
    assert "CONVOMITRA_SMTP_PASSWORD" not in child
