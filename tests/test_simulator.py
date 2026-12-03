from convomitra.core.communication import Relationship
from convomitra.core.conversation_engine import ConversationEngine
from convomitra.simulator import (
    RELATIONSHIPS,
    DiagnosticTextGenerator,
    build_simulation_engine,
    run_chat,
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



def test_simulator_does_not_store_unconfirmed_generated_reply(tmp_path, monkeypatch) -> None:
    engine = build_simulation_engine(
        tmp_path / "simulation.sqlite3",
        relationship=Relationship.CLOSE_FRIEND,
        generator=FakeGenerator(
            '{"action":"reply","text":"Office a jabo.","reaction":null}'
        ),
    )
    answers = iter(["ki koro?", "n", "/exit"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(answers))

    run_chat(engine)

    history = engine.history.get_recent(
        provider="local-simulator",
        contact_id="local-simulator-contact",
        limit=10,
    )
    assert len(history) == 1
    assert history[0].text == "ki koro?"
    assert history[0].is_from_owner is False


def test_simulator_stores_reply_only_after_owner_confirms_sent(tmp_path, monkeypatch) -> None:
    engine = build_simulation_engine(
        tmp_path / "simulation.sqlite3",
        relationship=Relationship.CLOSE_FRIEND,
        generator=FakeGenerator(
            '{"action":"reply","text":"Office a jabo.","reaction":null}'
        ),
    )
    answers = iter(["ki koro?", "yes", "/exit"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(answers))

    run_chat(engine)

    history = engine.history.get_recent(
        provider="local-simulator",
        contact_id="local-simulator-contact",
        limit=10,
    )
    assert len(history) == 2
    assert history[0].is_from_owner is False
    assert history[1].is_from_owner is True
    assert history[1].text == "Office a jabo."
