"""Funding signals via Harmonic.ai enrichment (needs HARMONIC_API_KEY).

Without a key, the source falls back to seed-list metadata (stage/headcount)
so filters still work — funding recency/amount just won't contribute to the score.
Crunchbase's API is paywalled; if you have access, add a CrunchbaseSource
following the README recipe.
"""
from __future__ import annotations

from datetime import datetime, timezone

import httpx

from ..config import settings
from ..models import Company, SourceResult
from .base import DataSource

HARMONIC_URL = "https://api.harmonic.ai/companies"


class FundingSource(DataSource):
    name = "funding"
    label = "Funding"

    def available(self) -> bool:
        return True  # always runs; degrades to seed metadata without a key

    async def fetch(self, company: Company, client: httpx.AsyncClient) -> SourceResult:
        if not settings.harmonic_api_key:
            return self._ok(
                metrics={
                    "stage": company.stage,
                    "headcount": company.headcount,
                    "total_funding_usd": None,
                    "days_since_last_round": None,
                },
                raw={"note": "HARMONIC_API_KEY not set — using seed metadata only"},
            )

        if not company.domain:
            return self._err("no domain configured (Harmonic enriches by website domain)")

        try:
            resp = await client.post(
                HARMONIC_URL,
                params={"website_domain": company.domain},
                headers={"apikey": settings.harmonic_api_key},
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()
        except httpx.HTTPError as e:
            return self._err(f"Harmonic error: {e}")

        funding = data.get("funding") or {}
        last_round_at = funding.get("last_funding_at")
        days_since = None
        if last_round_at:
            try:
                dt = datetime.fromisoformat(str(last_round_at).replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                days_since = (datetime.now(timezone.utc) - dt).days
            except ValueError:
                pass

        return self._ok(
            metrics={
                "stage": funding.get("funding_stage") or company.stage,
                "headcount": data.get("headcount") or company.headcount,
                "total_funding_usd": funding.get("funding_total"),
                "days_since_last_round": days_since,
            },
            raw={k: data.get(k) for k in ("name", "description", "funding", "headcount")},
        )
