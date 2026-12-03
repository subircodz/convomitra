"""Small interface shared by deterministic tests and real model adapters."""
from typing import Protocol


class TextGenerator(Protocol):
    """Generate one model completion from a fully constructed prompt."""

    def generate(self, prompt: str) -> str:
        """Return the raw model response."""
