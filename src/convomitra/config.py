"""Project environment loading shared by CONVOMITRA entry points."""

from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def load_project_environment(env_file: str | Path | None = None) -> None:
    """Load the project .env without overriding variables already in the process."""
    path = Path(env_file) if env_file is not None else PROJECT_ROOT / ".env"
    load_dotenv(dotenv_path=path, override=False)
