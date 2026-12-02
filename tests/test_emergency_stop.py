import sqlite3

import pytest

from convomitra.core.emergency_stop import EmergencyStopStore


def test_emergency_stop_is_active_on_first_initialization(tmp_path) -> None:
    store = EmergencyStopStore(tmp_path / "state.sqlite3")
    state = store.get_state()

    assert state.active is True
    assert state.reason == "startup_default"
    assert store.is_active() is True


def test_owner_can_explicitly_deactivate_and_state_persists(tmp_path) -> None:
    database_path = tmp_path / "state.sqlite3"
    store = EmergencyStopStore(database_path)

    state = store.deactivate("owner_enabled_automation")
    assert state.active is False
    assert state.reason == "owner_enabled_automation"

    reopened_store = EmergencyStopStore(database_path)
    assert reopened_store.is_active() is False


def test_stop_can_be_activated_again(tmp_path) -> None:
    store = EmergencyStopStore(tmp_path / "state.sqlite3")
    store.deactivate("owner_enabled_automation")

    state = store.activate("owner_requested_pause")
    assert state.active is True
    assert state.reason == "owner_requested_pause"


def test_missing_control_row_fails_closed(tmp_path) -> None:
    database_path = tmp_path / "state.sqlite3"
    EmergencyStopStore(database_path)
    connection = sqlite3.connect(database_path)
    try:
        connection.execute("DELETE FROM system_controls")
        connection.commit()
    finally:
        connection.close()

    store = EmergencyStopStore(database_path)
    state = store.get_state()
    assert state.active is True
    assert state.reason == "state_missing_fail_closed"


def test_blank_stop_reason_is_rejected(tmp_path) -> None:
    store = EmergencyStopStore(tmp_path / "state.sqlite3")
    with pytest.raises(ValueError, match="reason"):
        store.activate(" ")
    with pytest.raises(ValueError, match="reason"):
        store.deactivate("")
