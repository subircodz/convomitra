from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest

from convomitra.core.cooldowns import CooldownStore


def test_first_action_is_allowed_and_early_repeat_is_blocked(tmp_path) -> None:
    store = CooldownStore(tmp_path / "state.sqlite3")
    start = datetime(2026, 12, 3, 10, 0, tzinfo=UTC)

    assert store.try_acquire("contact", "contact-1", 60, now=start) is True
    assert store.try_acquire(
        "contact", "contact-1", 60, now=start + timedelta(seconds=59)
    ) is False


def test_action_is_allowed_at_exact_cooldown_boundary(tmp_path) -> None:
    store = CooldownStore(tmp_path / "state.sqlite3")
    start = datetime(2026, 12, 3, 10, 0, tzinfo=UTC)
    store.try_acquire("contact", "contact-1", 60, now=start)

    assert store.try_acquire(
        "contact", "contact-1", 60, now=start + timedelta(seconds=60)
    ) is True


def test_scope_and_subject_are_independent(tmp_path) -> None:
    store = CooldownStore(tmp_path / "state.sqlite3")
    start = datetime(2026, 12, 3, 10, 0, tzinfo=UTC)
    assert store.try_acquire("contact", "same-id", 300, now=start) is True
    assert store.try_acquire("rule", "same-id", 300, now=start) is True
    assert store.try_acquire("contact", "other-id", 300, now=start) is True


def test_cooldown_survives_store_recreation(tmp_path) -> None:
    database_path = tmp_path / "state.sqlite3"
    start = datetime(2026, 12, 3, 10, 0, tzinfo=UTC)
    CooldownStore(database_path).try_acquire("rule", "rule-1", 120, now=start)

    reopened_store = CooldownStore(database_path)
    assert reopened_store.try_acquire(
        "rule", "rule-1", 120, now=start + timedelta(seconds=30)
    ) is False


def test_zero_seconds_disables_wait_between_actions(tmp_path) -> None:
    store = CooldownStore(tmp_path / "state.sqlite3")
    start = datetime(2026, 12, 3, 10, 0, tzinfo=UTC)
    assert store.try_acquire("contact", "contact-1", 0, now=start) is True
    assert store.try_acquire("contact", "contact-1", 0, now=start) is True


def test_only_one_concurrent_action_acquires_cooldown(tmp_path) -> None:
    database_path = tmp_path / "concurrent.sqlite3"
    CooldownStore(database_path)
    now = datetime(2026, 12, 3, 10, 0, tzinfo=UTC)

    def attempt(_: int) -> bool:
        return CooldownStore(database_path).try_acquire(
            "contact", "contact-1", 300, now=now
        )

    with ThreadPoolExecutor(max_workers=12) as executor:
        results = list(executor.map(attempt, range(24)))

    assert results.count(True) == 1
    assert results.count(False) == 23


def test_naive_datetime_is_rejected(tmp_path) -> None:
    store = CooldownStore(tmp_path / "state.sqlite3")
    with pytest.raises(ValueError, match="timezone-aware"):
        store.try_acquire("contact", "contact-1", 10, now=datetime(2026, 12, 3))


@pytest.mark.parametrize("value", [-1, True, float("nan"), float("inf")])
def test_invalid_cooldown_duration_is_rejected(tmp_path, value) -> None:
    store = CooldownStore(tmp_path / "state.sqlite3")
    with pytest.raises(ValueError, match="non-negative"):
        store.try_acquire("contact", "contact-1", value)


def test_multi_key_acquisition_is_atomic_when_one_key_is_blocked(tmp_path) -> None:
    store = CooldownStore(tmp_path / "state.sqlite3")
    start = datetime(2026, 12, 3, 10, 0, tzinfo=UTC)
    assert store.try_acquire("rule", "rule-1", 300, now=start) is True

    acquired = store.try_acquire_many(
        (
            ("contact", "contact-1", 300),
            ("rule", "rule-1", 300),
        ),
        now=start + timedelta(seconds=10),
    )
    assert acquired is False

    # The contact key must not have been consumed by the failed combined attempt.
    assert store.try_acquire(
        "contact", "contact-1", 300, now=start + timedelta(seconds=10)
    ) is True


def test_multi_key_acquisition_records_all_keys_together(tmp_path) -> None:
    store = CooldownStore(tmp_path / "state.sqlite3")
    start = datetime(2026, 12, 3, 10, 0, tzinfo=UTC)
    assert store.try_acquire_many(
        (("contact", "contact-1", 60), ("rule", "rule-1", 120)),
        now=start,
    ) is True
    assert store.try_acquire("contact", "contact-1", 60, now=start) is False
    assert store.try_acquire("rule", "rule-1", 120, now=start) is False
