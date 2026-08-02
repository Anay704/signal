"""Hiring-velocity proxy: open job postings counted via SerpAPI's Google Jobs engine.

The absolute count is the level signal; velocity emerges from snapshot history
(the pipeline records every fetch, and scoring can compare against prior runs).
An Apify actor can be swapped in here instead — see README.
"""
from __future__ import annotations

import httpx

from ..config import settings
from ..models import Company, SourceResult
from .base import DataSource

SERPAPI_URL = "https://serpapi.com/search.json"


class JobsSource(DataSource):
    name = "jobs"
    label = "Hiring"

    def available(self) -> bool:
        return settings.serpapi_key is not None

    def unavailable_reason(self) -> str:
        return "SERPAPI_KEY not set"

    async def fetch(self, company: Company, client: httpx.AsyncClient) -> SourceResult:
        try:
            resp = await client.get(
                SERPAPI_URL,
                params={
                    "engine": "google_jobs",
                    "q": f"{company.name} jobs",
                    "api_key": settings.serpapi_key,
                },
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()
        except httpx.HTTPError as e:
            return self._err(f"SerpAPI error: {e}")

        if "error" in data:
            return self._err(f"SerpAPI error: {data['error']}")

        jobs = data.get("jobs_results", [])
        # keep only postings actually attributed to this company
        target = company.name.lower()
        matched = [j for j in jobs if target in str(j.get("company_name", "")).lower()]
        return self._ok(
            metrics={"job_count": len(matched), "job_results_total": len(jobs)},
            raw={"sample": [
                {"title": j.get("title"), "location": j.get("location")} for j in matched[:10]
            ]},
        )
