from convomitra.core.contacts import ApprovedContactStore


def test_contact_is_not_approved_by_default(tmp_path) -> None:
    store = ApprovedContactStore(tmp_path / "state.sqlite3")
    assert store.is_approved("contact-1") is False
    assert store.list_approved() == ()


def test_approval_is_persistent_after_store_recreation(tmp_path) -> None:
    database_path = tmp_path / "state.sqlite3"
    ApprovedContactStore(database_path).approve("contact-1")

    reopened_store = ApprovedContactStore(database_path)
    assert reopened_store.is_approved("contact-1") is True
    assert reopened_store.list_approved() == ("contact-1",)


def test_revoke_disables_contact_without_deleting_it(tmp_path) -> None:
    store = ApprovedContactStore(tmp_path / "state.sqlite3")
    store.approve("contact-1")

    assert store.revoke("contact-1") is True
    assert store.is_approved("contact-1") is False
    assert store.revoke("contact-1") is False


def test_approve_reenables_revoked_contact(tmp_path) -> None:
    store = ApprovedContactStore(tmp_path / "state.sqlite3")
    store.approve("contact-1")
    store.revoke("contact-1")
    store.approve("contact-1")

    assert store.is_approved("contact-1") is True


def test_approval_is_idempotent_and_list_is_sorted(tmp_path) -> None:
    store = ApprovedContactStore(tmp_path / "state.sqlite3")
    store.approve("contact-b")
    store.approve("contact-a")
    store.approve("contact-a")

    assert store.list_approved() == ("contact-a", "contact-b")


def test_blank_sender_id_is_rejected(tmp_path) -> None:
    store = ApprovedContactStore(tmp_path / "state.sqlite3")
    try:
        store.approve(" ")
    except ValueError as exc:
        assert "sender_id" in str(exc)
    else:
        raise AssertionError("Expected ValueError for blank sender ID")
