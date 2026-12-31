"""Settings from environment variables. Nothing secret has a default."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

HERE = Path(__file__).parent


@dataclass(frozen=True)
class Azure:
    endpoint: str
    key: str = field(repr=False)
    realtime_deployment: str = "gpt-realtime-2.1"
    live_deployment: str = "gpt-live-1.2"
    text_deployment: str = "gpt-6.3-astra"
    voice: str = "marin"


@dataclass(frozen=True)
class Settings:
    azure: Azure | None
    """Without Azure, a fake voice answers with a soft tone."""
    patient_file: Path
    """Who the voice model plays. The real patient is never part of this repository."""
    recordings: Path
    test_page: bool


@cache
def settings() -> Settings:
    env = os.environ
    endpoint, key = env.get("AZURE_OPENAI_ENDPOINT", "").rstrip("/"), env.get("AZURE_OPENAI_KEY", "")
    return Settings(
        azure=Azure(endpoint=endpoint, key=key) if endpoint and key else None,
        patient_file=Path(env.get("PATIENT_FILE") or HERE.parent / "personas" / "sample-patient.md"),
        recordings=Path(env.get("RECORDINGS_FOLDER") or HERE / "recordings"),
        test_page=env.get("TEST_PAGE") == "1",
    )
