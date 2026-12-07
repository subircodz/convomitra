from convomitra.core.contacts import ApprovedContactStore


def test_candidate_contact_list_can_be_managed_without_profiles(tmp_path) -> None:
    store = ApprovedContactStore(tmp_path / "contacts.sqlite3")

    store.approve("contact-1")
    store.approve("contact-2")

    assert store.list_approved() == ("contact-1", "contact-2")
    assert store.is_approved("contact-1")

    assert store.revoke("contact-1") is True
    assert store.revoke("contact-1") is False
    assert store.list_approved() == ("contact-2",)
