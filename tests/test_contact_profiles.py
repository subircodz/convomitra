from convomitra.core.communication import (
    AutonomyMode,
    CommunicationTone,
    ContactCommunicationProfile,
    LanguagePreference,
    Relationship,
)
from convomitra.core.contact_profiles import ContactProfileStore


def test_profile_store_round_trip_and_update(tmp_path) -> None:
    store = ContactProfileStore(tmp_path / "profiles.sqlite3")
    profile = ContactCommunicationProfile.for_relationship(
        "manager-1", Relationship.MANAGER
    )
    store.save(profile)

    loaded = store.get("manager-1")
    assert loaded == profile

    updated = ContactCommunicationProfile(
        contact_id="manager-1",
        relationship=Relationship.MANAGER,
        tone=CommunicationTone.PROFESSIONAL,
        language=LanguagePreference.ENGLISH,
        allow_reactions=True,
        autonomy=AutonomyMode.CONSERVATIVE,
        special_instructions="Keep work replies concise.",
    )
    store.save(updated)
    assert store.get("manager-1") == updated


def test_missing_profile_fails_back_to_conservative_respectful_defaults(tmp_path) -> None:
    store = ContactProfileStore(tmp_path / "profiles.sqlite3")
    profile = store.get_or_default("unconfigured")
    assert profile.relationship is Relationship.OTHER
    assert profile.tone is CommunicationTone.RESPECTFUL
    assert profile.autonomy is AutonomyMode.CONSERVATIVE
    assert not profile.allow_humour
    assert not profile.allow_teasing


def test_profile_store_lists_and_deletes_profiles(tmp_path) -> None:
    store = ContactProfileStore(tmp_path / "profiles.sqlite3")
    first = ContactCommunicationProfile.for_relationship("b", Relationship.FRIEND)
    second = ContactCommunicationProfile.for_relationship("a", Relationship.ELDER)
    store.save(first)
    store.save(second)

    assert [profile.contact_id for profile in store.list_profiles()] == ["a", "b"]
    assert store.delete("a")
    assert not store.delete("a")
    assert store.get("a") is None


def test_profile_does_not_approve_contact(tmp_path) -> None:
    from convomitra.core.contacts import ApprovedContactStore

    database = tmp_path / "shared.sqlite3"
    profiles = ContactProfileStore(database)
    approvals = ApprovedContactStore(database)
    profiles.save(ContactCommunicationProfile.for_relationship("new", Relationship.FRIEND))

    assert profiles.get("new") is not None
    assert not approvals.is_approved("new")
