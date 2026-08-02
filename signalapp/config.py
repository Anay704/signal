"""Central configuration: env vars, paths, constants."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
SEEDS_PATH = BASE_DIR / "seeds.yaml"
DB_PATH = DATA_DIR / "signal.db"

load_dotenv(BASE_DIR / ".env")


@dataclass
class Settings:
    github_token: str | None = field(default_factory=lambda: os.getenv("GITHUB_TOKEN") or None)
    serpapi_key: str | None = field(default_factory=lambda: os.getenv("SERPAPI_KEY") or None)
    producthunt_token: str | None = field(default_factory=lambda: os.getenv("PRODUCTHUNT_TOKEN") or None)
    harmonic_api_key: str | None = field(default_factory=lambda: os.getenv("HARMONIC_API_KEY") or None)
    anthropic_api_key: str | None = field(default_factory=lambda: os.getenv("ANTHROPIC_API_KEY") or None)
    anthropic_model: str = field(default_factory=lambda: os.getenv("ANTHROPIC_MODEL", "claude-opus-5"))
    cache_ttl_hours: float = field(default_factory=lambda: float(os.getenv("CACHE_TTL_HOURS", "24")))


settings = Settings()
DATA_DIR.mkdir(exist_ok=True)
