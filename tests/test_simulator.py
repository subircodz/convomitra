from convomitra.core.contacts import ApprovedContactStore
from convomitra.core.conversation_engine import ConversationEngine
from convomitra.simulator import (
    DiagnosticTextGenerator,
    build_simulation_engine,
    run_chat,
)


class FakeGenerator:
    def __init__(self, response: str) -> None:
        self.response = response
        self.prompts: list[str] = []

    def generate(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.response


def test_simulator_builds_engine_without_manual_profile(tmp_path) -> None:
    database = tmp_path / "simulation.sqlite3"
    engine = build_simulation_engine(
        database,
        generator=FakeGenerator(
            '{"action":"reply","text":"Hello there.","reaction":null,"reason":""}'
        ),
    )

    assert isinstance(engine, ConversationEngine)
    assert engine.provider == "local"
    assert engine.profiles.get("contact-1") is None
    assert not engine.approved_contacts.is_approved("contact-1")


def test_simulator_requires_explicit_contact_approval(tmp_path) -> None:
    database = tmp_path / "simulation.sqlite3"
    contacts = ApprovedContactStore(database)

    assert not contacts.is_approved("contact-1")
    contacts.approve("contact-1")
    assert contacts.is_approved("contact-1")
    contacts.revoke("contact-1")
    assert not contacts.is_approved("contact-1")


def test_diagnostic_generator_retains_last_raw_completion() -> None:
    response = '{"action":"reply","text":"Hello.","reaction":null,"reason":""}'
    generator = DiagnosticTextGenerator(FakeGenerator(response))

    assert generator.generate("prompt") == response
    assert generator.last_response == response


def test_simulator_does_not_store_unconfirmed_generated_reply(
    tmp_path, monkeypatch
) -> None:
    engine = build_simulation_engine(
        tmp_path / "simulation.sqlite3",
        generator=FakeGenerator(
            '{"action":"reply","text":"Office a jabo.","reaction":null,"reason":""}'
        ),
    )
    engine.approved_contacts.approve("contact-1")
    answers = iter(["ki koro?", "n", "/exit"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(answers))

    run_chat(engine, contact_id="contact-1")

    history = engine.history.get_recent(
        provider="local",
        contact_id="contact-1",
        limit=10,
    )
    assert len(history) == 1
    assert history[0].text == "ki koro?"
    assert history[0].is_from_owner is False


def test_simulator_stores_reply_only_after_owner_confirms_sent(
    tmp_path, monkeypatch
) -> None:
    engine = build_simulation_engine(
        tmp_path / "simulation.sqlite3",
        generator=FakeGenerator(
            '{"action":"reply","text":"Office a jabo.","reaction":null,"reason":""}'
        ),
    )
    engine.approved_contacts.approve("contact-1")
    answers = iter(["ki koro?", "yes", "/exit"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(answers))

    run_chat(engine, contact_id="contact-1")

    history = engine.history.get_recent(
        provider="local",
        contact_id="contact-1",
        limit=10,
    )
    assert len(history) == 2
    assert history[0].is_from_owner is False
    assert history[1].is_from_owner is True
    assert history[1].text == "Office a jabo."
