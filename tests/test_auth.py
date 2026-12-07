from __future__ import annotations

import pytest

from convomitra.auth import AuthError, AuthStore


def _configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONVOMITRA_SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("CONVOMITRA_SMTP_FROM", "noreply@example.test")
    monkeypatch.setenv("CONVOMITRA_PUBLIC_BASE_URL", "https://convomitra.example.test")
    monkeypatch.setenv("CONVOMITRA_ADMIN_EMAIL", "owner@example.test")


def test_password_hash_is_salted_and_verifiable() -> None:
    first = AuthStore._password_hash("a-long-test-password")
    second = AuthStore._password_hash("a-long-test-password")
    assert first != second
    assert AuthStore._password_matches("a-long-test-password", first)
    assert not AuthStore._password_matches("wrong-password", first)


def test_email_account_verification_and_session(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configured(monkeypatch)
    store = AuthStore(tmp_path / "auth.sqlite3")
    sent: dict[str, str] = {}

    def capture_email(email: str, name: str, token: str) -> None:
        sent.update(email=email, name=name, token=token)

    monkeypatch.setattr(store, "_send_verification", capture_email)
    message = store.create_email_account(
        "Workspace Owner", "OWNER@example.test", "a-long-test-password"
    )
    assert "verification" in message.lower()
    assert sent["email"] == "owner@example.test"

    with pytest.raises(AuthError, match="Verify your email"):
        store.authenticate_password("owner@example.test", "a-long-test-password")

    store.verify_email(sent["token"])
    user = store.authenticate_password("owner@example.test", "a-long-test-password")
    assert user["role"] == "admin"
    assert user["email_verified"] is True

    session = store.create_session(user)
    assert store.get_session_user(session)["email"] == "owner@example.test"
    store.revoke_session(session)
    assert store.get_session_user(session) is None


def test_duplicate_email_and_expired_or_invalid_verification(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configured(monkeypatch)
    store = AuthStore(tmp_path / "auth.sqlite3")
    monkeypatch.setattr(store, "_send_verification", lambda *_: None)
    store.create_email_account("Test User", "test@example.test", "a-long-test-password")

    with pytest.raises(AuthError, match="already exists"):
        store.create_email_account("Other User", "test@example.test", "another-long-password")

    with pytest.raises(AuthError, match="invalid or expired"):
        store.verify_email("not-a-real-token")


def test_login_attempts_are_throttled(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configured(monkeypatch)
    store = AuthStore(tmp_path / "auth.sqlite3")
    sent: dict[str, str] = {}
    monkeypatch.setattr(
        store, "_send_verification",
        lambda email, name, token: sent.update(token=token),
    )
    store.create_email_account("Test User", "test@example.test", "a-long-test-password")
    store.verify_email(sent["token"])

    for _ in range(10):
        with pytest.raises(AuthError, match="incorrect"):
            store.authenticate_password("test@example.test", "incorrect-password")
    with pytest.raises(AuthError, match="Too many sign-in attempts"):
        store.authenticate_password("test@example.test", "a-long-test-password")


def test_admin_role_is_selected_from_environment(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configured(monkeypatch)
    monkeypatch.delenv("CONVOMITRA_ADMIN_EMAIL", raising=False)
    store = AuthStore(tmp_path / "auth.sqlite3")
    sent: dict[str, str] = {}
    monkeypatch.setattr(
        store, "_send_verification",
        lambda email, name, token: sent.update(token=token),
    )
    store.create_email_account("Test User", "test@example.test", "a-long-test-password")
    store.verify_email(sent["token"])
    user = store.authenticate_password("test@example.test", "a-long-test-password")
    assert user["role"] == "user"

    monkeypatch.setenv("CONVOMITRA_ADMIN_EMAIL", "test@example.test")
    session = store.create_session(user)
    assert store.get_session_user(session)["role"] == "admin"
