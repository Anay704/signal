"""Core data structures shared across the pipeline, scoring, and UI."""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any


@dataclass
class Company:
    name: str
    domain: str | None = None
    github_repo: str | None = None  # "org/repo"
    sector: str | None = None
    stage: str | None = None
    headcount: int | None = None

    @property
    def id(self) -> str:
        """Stable slug used as the cache/DB key."""
        return re.sub(r"[^a-z0-9]+", "-", self.name.lower()).strip("-")

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Company":
        return cls(
            name=str(d["name"]),
            domain=d.get("domain") or None,
            github_repo=d.get("github_repo") or None,
            sector=d.get("sector") or None,
            stage=d.get("stage") or None,
            headcount=int(d["headcount"]) if d.get("headcount") else None,
        )

    @classmethod
    def parse_lines(cls, text: str) -> list["Company"]:
        """Parse pasted input. One company per line:

            Name
            Name, domain.com
            Name, domain.com, org/repo
        """
        companies = []
        for line in text.splitlines():
            parts = [p.strip() for p in line.split(",")]
            if not parts or not parts[0]:
                continue
            companies.append(cls(
                name=parts[0],
                domain=parts[1] if len(parts) > 1 and parts[1] else None,
                github_repo=parts[2] if len(parts) > 2 and parts[2] else None,
            ))
        return companies


@dataclass
class SourceResult:
    """Outcome of fetching one signal source for one company."""
    source: str
    ok: bool
    metrics: dict[str, float | int | str | None] = field(default_factory=dict)
    series: dict[str, list[float]] = field(default_factory=dict)  # trend data for sparklines
    raw: Any = None
    error: str | None = None
    fetched_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    from_cache: bool = False

    def to_json(self) -> dict:
        return asdict(self)

    @classmethod
    def from_json(cls, d: dict) -> "SourceResult":
        return cls(**d)


@dataclass
class SignalScore:
    """One weighted component of the composite score."""
    signal: str
    score: float | None       # 0-100, None if the signal has no data
    weight: float             # the weight actually applied (post-renormalization)
    detail: str = ""


@dataclass
class CompositeScore:
    company_id: str
    total: float | None
    parts: list[SignalScore] = field(default_factory=list)
