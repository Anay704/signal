"""Base class every data source implements."""
from __future__ import annotations

from abc import ABC, abstractmethod

import httpx

from ..models import Company, SourceResult


class DataSource(ABC):
    #: unique key, used for caching and scoring
    name: str = ""
    #: human-readable label for the UI
    label: str = ""

    def available(self) -> bool:
        """False when a required API key is missing — the source is skipped."""
        return True

    def unavailable_reason(self) -> str:
        return "missing API key"

    @abstractmethod
    async def fetch(self, company: Company, client: httpx.AsyncClient) -> SourceResult:
        """Fetch signals for one company. Must not raise — return an error result instead."""

    def _ok(self, metrics: dict, series: dict | None = None, raw=None) -> SourceResult:
        return SourceResult(source=self.name, ok=True, metrics=metrics, series=series or {}, raw=raw)

    def _err(self, message: str) -> SourceResult:
        return SourceResult(source=self.name, ok=False, error=message)
