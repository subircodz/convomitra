from __future__ import annotations

import sqlite3

import pytest

from convomitra.core.email_otp import EmailOtpStore


@pytest.fixture
def otp_store(tmp_path):
    return EmailOtpStore(tmp_path / "otp.sqlite3", pepper="test-pepper-" + "x" * 32)


def test_otp_is_single_use_and_database_stores_only_hashes(otp_store):
    issued = otp_store.issue("account-1", "user@example.test")
    with sqlite3.connect(otp_store.database_path) as db:
        stored = " ".join(str(value) for row in db.execute(
            "SELECT * FROM email_otp_challenges"
        ) for value in row)
    assert issued["code"] not in stored
    assert issued["challenge_token"] not in stored
    assert otp_store.verify(issued["challenge_token"], issued["code"]) == "account-1"
    assert otp_store.verify(issued["challenge_token"], issued["code"]) is None
    with sqlite3.connect(otp_store.database_path) as db:
        assert db.execute("SELECT COUNT(*) FROM email_otp_challenges").fetchone()[0] == 0


def test_otp_resend_cooldown_survives_consumption(otp_store):
    issued = otp_store.issue("account-1", "user@example.test")
    assert otp_store.verify(issued["challenge_token"], issued["code"]) == "account-1"
    with pytest.raises(ValueError, match="wait"):
        otp_store.issue("account-1", "user@example.test")


def test_otp_locks_after_five_incorrect_attempts(otp_store):
    issued = otp_store.issue("account-1", "user@example.test")
    for _ in range(5):
        assert otp_store.verify(issued["challenge_token"], "999999") is None
    assert otp_store.verify(issued["challenge_token"], issued["code"]) is None


def test_otp_requires_server_pepper(tmp_path, monkeypatch):
    monkeypatch.delenv("CONVOMITRA_OTP_PEPPER", raising=False)
    with pytest.raises(RuntimeError, match="CONVOMITRA_OTP_PEPPER"):
        EmailOtpStore(tmp_path / "otp.sqlite3")


def test_malformed_code_cannot_match_a_zero_code(tmp_path):
    from convomitra.core import email_otp

    original = email_otp.secrets.randbelow
    email_otp.secrets.randbelow = lambda _limit: 0
    try:
        store = EmailOtpStore(tmp_path / "zero.sqlite3", pepper="test-pepper-" + "x" * 32)
        issued = store.issue("account-2", "zero@example.test")
        assert issued["code"] == "000000"
        assert store.verify(issued["challenge_token"], "not-a-code") is None
    finally:
        email_otp.secrets.randbelow = original


def test_email_address_is_validated(otp_store):
    with pytest.raises(ValueError, match="valid email"):
        otp_store.issue("account-3", "attacker@example.test\\r\\nBcc:evil@example.test")
