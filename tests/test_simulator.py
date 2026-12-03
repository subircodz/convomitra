from convomitra.core.communication import Relationship
from convomitra.core.conversation_engine import ConversationEngine
from convomitra.simulator import RELATIONSHIPS, build_simulation_engine


class FakeGenerator:
    def generate(self, prompt: str) -> str:
        return '{"action":"reply","text":"Hello there.","reaction":null}'


def test_simulator_builds_an_isolated_approved_contact(tmp_path) -> None:
    engine = build_simulation_engine(
        tmp_path / "simulation.sqlite3",
        relationship=Relationship.MANAGER,
        generator=FakeGenerator(),
    )
    assert isinstance(engine, ConversationEngine)
    assert engine.approved_contacts.is_approved("local-simulator-contact")
    profile = engine.profiles.get("local-simulator-contact")
    assert profile is not None
    assert profile.relationship is Relationship.MANAGER


def test_simulator_exposes_expected_relationship_profiles() -> None:
    assert RELATIONSHIPS["1"][1] is Relationship.ELDER
    assert RELATIONSHIPS["2"][1] is Relationship.MANAGER
    assert RELATIONSHIPS["4"][1] is Relationship.CLOSE_FRIEND
