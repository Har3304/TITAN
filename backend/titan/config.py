"""Runtime settings. Everything comes from the environment; secrets never leave the server."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass
class Settings:
    db_url: str = field(default_factory=lambda: os.environ.get("TITAN_DB_URL", f"sqlite:///{ROOT / 'data' / 'titan.db'}"))
    frontend_dist: Path = field(default_factory=lambda: Path(os.environ.get("TITAN_FRONTEND_DIST", ROOT / "frontend" / "dist")))
    models_file: Path = field(default_factory=lambda: Path(os.environ.get("TITAN_MODELS_FILE", ROOT / "config" / "models.json")))
    sync_runs: bool = field(default_factory=lambda: os.environ.get("TITAN_SYNC_RUNS", "0") == "1")
    session_hours: int = field(default_factory=lambda: _int("TITAN_SESSION_HOURS", 12))
    max_upload_bytes: int = field(default_factory=lambda: _int("TITAN_MAX_UPLOAD_BYTES", 5_000_000))
    max_rows: int = field(default_factory=lambda: _int("TITAN_MAX_ROWS", 100_000))
    max_field_chars: int = field(default_factory=lambda: _int("TITAN_MAX_FIELD_CHARS", 500))
    approval_hours: int = field(default_factory=lambda: _int("TITAN_APPROVAL_HOURS", 24))
    # model provider (optional). "none" keeps the product fully disconnected.
    llm_provider: str = field(default_factory=lambda: os.environ.get("TITAN_LLM_PROVIDER", "none").lower())
    llm_model: str = field(default_factory=lambda: os.environ.get("TITAN_LLM_MODEL", ""))
    llm_base_url: str = field(default_factory=lambda: os.environ.get("TITAN_LLM_BASE_URL", ""))
    hf_token: str = field(default_factory=lambda: os.environ.get("HF_TOKEN", ""), repr=False)
    groq_key: str = field(default_factory=lambda: os.environ.get("GROQ_API_KEY", ""), repr=False)
    llm_timeout_s: float = field(default_factory=lambda: _float("TITAN_LLM_TIMEOUT_S", 30))
    llm_retries: int = field(default_factory=lambda: _int("TITAN_LLM_RETRIES", 2))
    llm_cooldown_s: float = field(default_factory=lambda: _float("TITAN_LLM_COOLDOWN_S", 60))
    llm_max_steps: int = field(default_factory=lambda: _int("TITAN_LLM_MAX_STEPS", 6))
    llm_token_ceiling: int = field(default_factory=lambda: _int("TITAN_LLM_TOKEN_CEILING", 12_000))
    llm_cost_ceiling_usd: float = field(default_factory=lambda: _float("TITAN_LLM_COST_CEILING_USD", 0.05))
    replay_file: str = field(default_factory=lambda: os.environ.get("TITAN_REPLAY_FILE", ""))

    def model_catalog(self) -> dict:
        try:
            return json.loads(self.models_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"models": {}}


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reset_settings() -> None:
    global _settings
    _settings = None
