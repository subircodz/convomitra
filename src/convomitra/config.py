"""Project environment loading shared by CONVOMITRA entry points."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def load_project_environment(env_file: str | Path | None = None) -> None:
    """Load the project .env without overriding variables already in the process."""
    if os.environ.get("CONVOMITRA_DISABLE_PROJECT_DOTENV", "").lower() in {"1", "true", "yes"}:
        return
    configured = os.environ.get("CONVOMITRA_ENV_FILE")
    path = Path(env_file) if env_file is not None else Path(configured) if configured else PROJECT_ROOT / ".env"
    load_dotenv(dotenv_path=path, override=False)
