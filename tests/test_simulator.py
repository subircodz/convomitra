from convomitra.core.communication import ConversationMessage
from convomitra.core.conversation_engine import ConversationEngine
from convomitra.simulator import (
    DiagnosticTextGenerator,
    build_simulation_engine,
    run_chat,
)


class FakeGenerator:
    def __init__(self, response: str) -> None:
        self.response = response

    def generate(self, prompt: str) -> str:
        return self.response


def test_simulator_builds_engine_without_auto_approving_contact(tmp_path) -> None:
    engine = build_simulation_engine(
        tmp_path / "simulation.sqlite3",
        generator=FakeGenerator('{"action":"reply","text":"Hello there.","reaction":null}'),
    )

    assert isinstance(engine, ConversationEngine)
    assert not engine.approved_contacts.is_approved("local-simulator-contact")
    assert engine.profiles.get("local-simulator-contact") is None


def test_diagnostic_generator_retains_last_raw_completion() -> None:
    response = '{"action":"reply","text":null,"reaction":null}'
    generator = DiagnosticTextGenerator(FakeGenerator(response))

    assert generator.generate("prompt") == response
    assert generator.last_response == response


def _build_approved_simulator(tmp_path):
    engine = build_simulation_engine(
        tmp_path / "simulation.sqlite3",
        generator=FakeGenerator(
            '{"action":"reply","text":"Tumi bolo, ki khobor?","reaction":null}'
        ),
    )
    engine.approved_contacts.approve("local-simulator-contact")
    return engine


def _run_chat_with_answers(monkeypatch, engine, answers) -> None:
    answer_iter = iter(answers)
    monkeypatch.setattr(
        "builtins.input", lambda _prompt="": next(answer_iter)
    )
    run_chat(engine, contact_id="local-simulator-contact")


def test_simulator_does_not_store_unconfirmed_generated_reply(
    tmp_path, monkeypatch
) -> None:
    engine = _build_approved_simulator(tmp_path)
    _run_chat_with_answers(monkeypatch, engine, ["ki koro?", "n", "/exit"])

    history = engine.history.get_recent(
        provider="local",
        contact_id="local-simulator-contact",
        limit=10,
    )

    assert len(history) == 1
    assert history[0].text == "ki koro?"
    assert history[0].is_from_owner is False


def test_simulator_stores_reply_only_after_owner_confirms_sent(
    tmp_path, monkeypatch
) -> None:
    engine = _build_approved_simulator(tmp_path)
    _run_chat_with_answers(monkeypatch, engine, ["ki koro?", "yes", "/exit"])

    history = engine.history.get_recent(
        provider="local",
        contact_id="local-simulator-contact",
        limit=10,
    )

    assert len(history) == 2
    assert history[0].text == "ki koro?"
    assert history[0].is_from_owner is False
    assert history[1].is_from_owner is True
    assert history[1].text == "Tumi bolo, ki khobor?"
    assert isinstance(history[1], ConversationMessage)
