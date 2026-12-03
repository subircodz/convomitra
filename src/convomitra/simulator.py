"""Interactive local conversation simulator. It never connects to a messaging provider."""

from __future__ import annotations

import argparse
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from convomitra.core.communication import (
    ContactCommunicationProfile,
    ConversationMessage,
    Relationship,
)
from convomitra.core.contact_policy import SenderKind
from convomitra.core.contact_profiles import ContactProfileStore
from convomitra.core.contacts import ApprovedContactStore
from convomitra.core.conversation_engine import (
    ConversationEngine,
    DraftAction,
    DraftStatus,
)
from convomitra.core.conversation_history import ConversationHistoryStore
from convomitra.llm.ollama import OllamaTextGenerator
from convomitra.llm.protocol import TextGenerator


RELATIONSHIPS = {
    "1": ("Elder", Relationship.ELDER),
    "2": ("Manager", Relationship.MANAGER),
    "3": ("Friend", Relationship.FRIEND),
    "4": ("Close friend", Relationship.CLOSE_FRIEND),
    "5": ("Other / conservative", Relationship.OTHER),
}


class DiagnosticTextGenerator:
    """Retain the last completion so opt-in simulator diagnostics can show it."""

    def __init__(self, generator: TextGenerator) -> None:
        self.generator = generator
        self.last_response: str | None = None

    def generate(self, prompt: str) -> str:
        self.last_response = None
        response = self.generator.generate(prompt)
        self.last_response = response
        return response


def build_simulation_engine(
    database_path: str | Path,
    *,
    relationship: Relationship,
    generator: TextGenerator,
) -> ConversationEngine:
    """Build an isolated engine with one explicitly approved synthetic contact."""
    contact_id = "local-simulator-contact"
    approved = ApprovedContactStore(database_path)
    approved.approve(contact_id)
    profiles = ContactProfileStore(database_path)
    profiles.save(ContactCommunicationProfile.for_relationship(contact_id, relationship))
    history = ConversationHistoryStore(database_path)
    return ConversationEngine(
        provider="local-simulator",
        approved_contacts=approved,
        profiles=profiles,
        history=history,
        generator=generator,
    )


def run_chat(
    engine: ConversationEngine,
    *,
    diagnostic_generator: DiagnosticTextGenerator | None = None,
    debug_llm: bool = False,
) -> None:
    """Read synthetic inbound turns and print drafts without dispatching them."""
    contact_id = "local-simulator-contact"
    turn = 0
    print("\nLocal simulation only. Nothing is sent to WhatsApp.")
    print("Type /exit to stop. Use one message per line.\n")
    while True:
        try:
            incoming = input("Contact > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nSimulation ended.")
            return
        if incoming.lower() in {"/exit", "/quit"}:
            print("Simulation ended.")
            return
        if not incoming:
            continue

        turn += 1
        now = datetime.now(UTC) + timedelta(seconds=turn)
        message = ConversationMessage(
            message_id=f"sim-inbound-{turn}",
            sender_id=contact_id,
            text=incoming,
            sent_at=now,
            is_from_owner=False,
        )
        try:
            draft = engine.draft_for_inbound(
                message, sender_kind=SenderKind.PERSONAL
            )
        except Exception as exc:
            print(f"\nGeneration failed safely: {exc}")
            if debug_llm and diagnostic_generator is not None:
                raw = diagnostic_generator.last_response
                if raw is not None:
                    print("Raw model response (debug):")
                    print(raw)
                else:
                    print("No model completion was captured.")
            print()
            continue

        print(f"\nDecision: {draft.action.value} | Status: {draft.status.value}")
        if draft.text:
            print(f"CONVOMITRA draft > {draft.text}")
        elif draft.reaction:
            print(f"CONVOMITRA reaction draft > {draft.reaction}")
        elif draft.status is DraftStatus.REQUIRES_REVIEW:
            print("Owner review required. No message was sent.")
        else:
            print("No reply proposed.")
        if draft.reason:
            print(f"Reason: {draft.reason}")

        # Preserve the simulated owner's reply as context for the next turn.
        if draft.action is DraftAction.REPLY and draft.text:
            owner_message = ConversationMessage(
                message_id=f"sim-owner-{turn}",
                sender_id="simulated-owner",
                text=draft.text,
                sent_at=now + timedelta(microseconds=1),
                is_from_owner=True,
            )
            engine.history.add_message(
                provider="local-simulator",
                contact_id=contact_id,
                message=owner_message,
            )
        print()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Test CONVOMITRA's conversation engine locally without WhatsApp."
    )
    parser.add_argument("--model", default="phi3:mini", help="Ollama model (default: phi3:mini)")
    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:11434",
        help="Ollama base URL (default: local Ollama)",
    )
    parser.add_argument(
        "--timeout", type=float, default=90.0, help="Ollama timeout in seconds"
    )
    parser.add_argument(
        "--debug-llm",
        action="store_true",
        help="Print the raw model completion when the conversation engine rejects it.",
    )
    args = parser.parse_args()

    print("Choose a synthetic contact profile:")
    for key, (label, _) in RELATIONSHIPS.items():
        print(f"  {key}. {label}")
    choice = input("Profile [1-5]: ").strip()
    if choice not in RELATIONSHIPS:
        parser.error("Choose a profile from 1 to 5.")
    label, relationship = RELATIONSHIPS[choice]
    diagnostic_generator = DiagnosticTextGenerator(
        OllamaTextGenerator(
            model=args.model,
            base_url=args.base_url,
            timeout_seconds=args.timeout,
        )
    )

    with tempfile.TemporaryDirectory(prefix="convomitra-sim-") as temp_dir:
        engine = build_simulation_engine(
            Path(temp_dir) / "simulation.sqlite3",
            relationship=relationship,
            generator=diagnostic_generator,
        )
        print(f"\nProfile: {label} | Model: {args.model}")
        if args.debug_llm:
            print("LLM diagnostics enabled. Raw completions may contain private conversation text.")
        run_chat(
            engine,
            diagnostic_generator=diagnostic_generator,
            debug_llm=args.debug_llm,
        )


if __name__ == "__main__":
    main()
