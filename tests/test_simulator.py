from convomitra.core.communication import Relationship
from convomitra.core.conversation_engine import ConversationEngine
from convomitra.simulator import (
    RELATIONSHIPS,
    DiagnosticTextGenerator,
    build_simulation_engine,
)


class FakeGenerator:
    def __init__(self, response: str) -> None:
        self.response = response

    def generate(self, prompt: str) -> str:
        return self.response


def test_simulator_builds_an_isolated_approved_contact(tmp_path) -> None:
    engine = build_simulation_engine(
        tmp_path / "simulation.sqlite3",
        relationship=Relationship.MANAGER,
        generator=FakeGenerator('{"action":"reply","text":"Hello there.","reaction":null}'),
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


def test_diagnostic_generator_retains_last_raw_completion() -> None:
    generator = DiagnosticTextGenerator(
        FakeGenerator('{"action":"reply","text":null,"reaction":null}')
    )
    assert generator.generate("prompt") == '{"action":"reply","text":null,"reaction":null}'
    assert generator.last_response == '{"action":"reply","text":null,"reaction":null}'
