"""Interactive local conversation simulator. It never connects to a messaging provider."""

from __future__ import annotations

import argparse
import uuid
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
from convomitra.llm.nvidia import (
    DEFAULT_NVIDIA_MODEL,
    NvidiaNemotronTextGenerator,
)
from convomitra.llm.ollama import OllamaTextGenerator

RELATIONSHIPS = {
    "1": ("Elder", Relationship.ELDER),
    "2": ("Manager", Relationship.MANAGER),
    "3": ("Friend", Relationship.FRIEND),
    "4": ("Close friend", Relationship.CLOSE_FRIEND),
    "5": ("Other / conservative", Relationship.OTHER),
}


class DiagnosticTextGenerator:
    """Retain the last completion so opt-in simulator diagnostics can show it."""

    def __init__(self, generator) -> None:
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
    generator,
    contact_id: str = "local-simulator-contact",
) -> ConversationEngine:
    """Build an engine for a contact already present in the candidate allowlist."""
    approved = ApprovedContactStore(database_path)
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
    contact_id: str = "local-simulator-contact",
) -> None:
    """Read test turns; only owner-confirmed replies enter persistent history."""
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

        message_id = f"sim-inbound-{uuid.uuid4().hex}"
        now = datetime.now(UTC)
        previous = engine.history.get_recent(
            provider="local-simulator", contact_id=contact_id, limit=1
        )
        if previous and now <= previous[-1].sent_at:
            now = previous[-1].sent_at + timedelta(microseconds=1)
        message = ConversationMessage(
            message_id=message_id,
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

        if draft.action is DraftAction.REPLY and draft.text:
            try:
                confirmation = input(
                    "Did you actually send this draft? [y/N]: "
                ).strip().lower()
            except (EOFError, KeyboardInterrupt):
                print("\\nDraft not added to history.")
                return
            if confirmation in {"y", "yes"}:
                owner_message = ConversationMessage(
                    message_id=f"sim-owner-{uuid.uuid4().hex}",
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
                print("Confirmed. Draft added to simulated owner history.")
            else:
                print("Not confirmed. Draft will not be treated as sent.")
        print()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Test CONVOMITRA's conversation engine locally without WhatsApp."
    )
    parser.add_argument(
        "--database",
        type=Path,
        default=Path.home() / ".local/share/convomitra/simulator.sqlite3",
        help="Persistent local simulator database (default: ~/.local/share/convomitra/simulator.sqlite3).",
    )
    parser.add_argument(
        "--contact-id",
        default="local-simulator-contact",
        help="Stable test contact ID whose conversation history is reused.",
    )
    parser.add_argument(
        "--add-candidate",
        action="append",
        default=[],
        metavar="CONTACT_ID",
        help="Add an explicitly approved personal contact ID; may be repeated.",
    )
    parser.add_argument(
        "--remove-candidate",
        action="append",
        default=[],
        metavar="CONTACT_ID",
        help="Revoke an approved contact ID; may be repeated.",
    )
    parser.add_argument(
        "--list-candidates",
        action="store_true",
        help="List currently approved contact IDs and exit.",
    )
    parser.add_argument(
        "--provider",
        choices=("ollama", "nvidia"),
        default="ollama",
        help="Model provider (default: ollama).",
    )
    parser.add_argument(
        "--model",
        default=None,
        help=(
            "Model ID/name. Defaults to phi3:mini for Ollama or "
            "Nemotron 3.5 Lightning for NVIDIA."
        ),
    )
    parser.add_argument(
        "--base-url",
        default=None,
        help="Optional provider API base URL.",
    )
    parser.add_argument(
        "--timeout", type=float, default=None,
        help="Request timeout in seconds (default: 90 Ollama, 120 NVIDIA).",
    )
    parser.add_argument(
        "--debug-llm",
        action="store_true",
        help="Print the raw model completion when the conversation engine rejects it.",
    )
    args = parser.parse_args()

    candidate_store = ApprovedContactStore(args.database)
    for candidate_id in args.add_candidate:
        candidate_store.approve(candidate_id)
    for candidate_id in args.remove_candidate:
        candidate_store.revoke(candidate_id)
    if args.list_candidates:
        for candidate_id in candidate_store.list_approved():
            print(candidate_id)
        return
    if args.add_candidate or args.remove_candidate:
        print("Candidate list updated.")
        return
    if not candidate_store.is_approved(args.contact_id):
        parser.error("This contact is not a candidate. Add it first with --add-candidate CONTACT_ID.")

    print("Choose a test contact profile:")
    for key, (label, _) in RELATIONSHIPS.items():
        print(f"  {key}. {label}")
    choice = input("Profile [1-5]: ").strip()
    if choice not in RELATIONSHIPS:
        parser.error("Choose a profile from 1 to 5.")
    label, relationship = RELATIONSHIPS[choice]

    if args.provider == "nvidia":
        model = args.model or DEFAULT_NVIDIA_MODEL
        generator = NvidiaNemotronTextGenerator(
            model=model,
            base_url=args.base_url or "https://integrate.api.nvidia.com/v1",
            timeout_seconds=args.timeout or 120.0,
            enable_thinking=False,
        )
        print("NVIDIA conversational mode: thinking disabled; JSON output enforced.")
    else:
        model = args.model or "phi3:mini"
        generator = OllamaTextGenerator(
            model=model,
            base_url=args.base_url or "http://127.0.0.1:11434",
            timeout_seconds=args.timeout or 90.0,
        )

    diagnostic_generator = DiagnosticTextGenerator(generator)
    engine = build_simulation_engine(
        args.database,
        relationship=relationship,
        generator=diagnostic_generator,
        contact_id=args.contact_id,
    )
    print(f"\nProfile: {label} | Contact: {args.contact_id} | Provider: {args.provider} | Model: {model}")
    print(f"History database: {args.database}")
    if args.debug_llm:
        print("LLM diagnostics enabled. Raw completions may contain private conversation text.")
    run_chat(
        engine,
        diagnostic_generator=diagnostic_generator,
        debug_llm=args.debug_llm,
        contact_id=args.contact_id,
    )


if __name__ == "__main__":
    main()
