from __future__ import annotations

import hashlib

import pytest

from convomitra.core.accounts import AccountStore


@pytest.fixture
def store(tmp_path):
    return AccountStore(tmp_path / "accounts.sqlite3", max_accounts=3)


def bootstrap(store):
    return store.bootstrap_admin("owner", "owner-password-long")


def test_bootstrap_admin_is_one_time(store):
    owner = bootstrap(store)
    assert owner["role"] == "admin"
    with pytest.raises(ValueError, match="already been created"):
        store.bootstrap_admin("second", "another-password-long")


def test_invitation_registration_and_single_use(store):
    owner = bootstrap(store)
    invitation = store.create_invitation(owner["id"])
    member = store.register(invitation["token"], "guest.one", "guest-password-long")
    assert member["role"] == "member"
    with pytest.raises(ValueError, match="invalid, expired or already used"):
        store.register(invitation["token"], "guest.two", "another-password-long")


def test_invitation_requires_active_admin(store):
    with pytest.raises(PermissionError):
        store.create_invitation("not-an-admin")


def test_admin_can_revoke_unused_invitation(store):
    owner = bootstrap(store)
    invitation = store.create_invitation(owner["id"])
    assert store.revoke_invitation(owner["id"], invitation["token"])
    assert not store.revoke_invitation(owner["id"], invitation["token"])
    with pytest.raises(ValueError, match="invalid, expired or already used"):
        store.register(invitation["token"], "guest", "guest-password-long")


def test_expired_invitation_is_rejected(store):
    owner = bootstrap(store)
    invitation = store.create_invitation(owner["id"], expires_in_seconds=60)
    token_hash = hashlib.sha256(invitation["token"].encode()).hexdigest()
    with store._connection() as connection:
        connection.execute(
            "UPDATE invitations SET expires_at = '2000-01-01T00:00:00+00:00' "
            "WHERE token_hash = ?",
            (token_hash,),
        )
    with pytest.raises(ValueError, match="invalid, expired or already used"):
        store.register(invitation["token"], "guest", "guest-password-long")


def test_account_and_pending_invitation_limit(store):
    owner = bootstrap(store)
    first = store.create_invitation(owner["id"])
    store.create_invitation(owner["id"])
    with pytest.raises(ValueError, match="limit is reached"):
        store.create_invitation(owner["id"])
    store.register(first["token"], "guest.one", "guest-password-long")
    with pytest.raises(ValueError, match="limit is reached"):
        store.create_invitation(owner["id"])


def test_password_authentication_and_session_csrf(store):
    owner = bootstrap(store)
    assert store.authenticate_password("owner", "wrong-password-long") is None
    assert store.authenticate_password("owner", "owner-password-long" + "x" * 300) is None
    account = store.authenticate_password("OWNER", "owner-password-long")
    assert account and account["id"] == owner["id"]

    session = store.create_session(owner["id"])
    assert store.authenticate_session(session["session_token"])["id"] == owner["id"]
    assert store.verify_csrf(session["session_token"], session["csrf_token"])
    assert not store.verify_csrf(session["session_token"], "wrong-csrf-token")
    assert store.revoke_session(session["session_token"])
    assert store.authenticate_session(session["session_token"]) is None


def test_disabling_member_revokes_existing_sessions(store):
    owner = bootstrap(store)
    invite = store.create_invitation(owner["id"])
    member = store.register(invite["token"], "member.one", "member-password-long")
    session = store.create_session(member["id"])
    assert store.disable_account(owner["id"], member["id"])
    assert store.authenticate_session(session["session_token"]) is None
    assert not store.authenticate_password("member.one", "member-password-long")
    assert not store.disable_account(owner["id"], owner["id"])


def test_password_and_username_validation(store):
    with pytest.raises(ValueError, match="12 characters"):
        store.bootstrap_admin("owner", "short")
    with pytest.raises(ValueError, match="Username"):
        store.bootstrap_admin("bad username", "owner-password-long")


def test_database_does_not_store_raw_tokens_or_passwords(store):
    owner = bootstrap(store)
    invitation = store.create_invitation(owner["id"])
    member = store.register(invitation["token"], "member.one", "member-password-long")
    session = store.create_session(member["id"])
    with store._connection() as connection:
        values = " ".join(
            str(value)
            for table in ("accounts", "invitations", "account_sessions")
            for row in connection.execute(f"SELECT * FROM {table}").fetchall()
            for value in tuple(row)
        )
    for secret in (
        "owner-password-long", "member-password-long",
        invitation["token"], session["session_token"], session["csrf_token"],
    ):
        assert secret not in values
