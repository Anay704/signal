"""Async fetch orchestration: cache check → concurrent fetch → cache + snapshot write."""
from __future__ import annotations

import asyncio

import httpx

from . import db
from .config import settings
from .models import Company, SourceResult
from .sources import build_sources
from .sources.base import DataSource

CompanyResults = dict[str, SourceResult]  # source name -> result

_CONCURRENCY = 8


async def _fetch_one(
    company: Company,
    source: DataSource,
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    force: bool,
) -> SourceResult:
    if not force:
        cached = db.get_cached(company.id, source.name, settings.cache_ttl_hours)
        if cached is not None:
            result = SourceResult.from_json(cached)
            result.from_cache = True
            return result

    if not source.available():
        return SourceResult(source=source.name, ok=False,
                            error=f"skipped: {source.unavailable_reason()}")

    async with sem:
        result = await source.fetch(company, client)

    db.set_cached(company.id, source.name, result.to_json())
    if result.ok:
        db.add_snapshot(company.id, source.name, result.metrics)
    return result


async def collect_async(companies: list[Company], force: bool = False) -> dict[str, CompanyResults]:
    """Fetch every signal for every company concurrently.

    Returns {company_id: {source_name: SourceResult}}.
    """
    db.init_db()
    sources = build_sources()
    sem = asyncio.Semaphore(_CONCURRENCY)

    async with httpx.AsyncClient(follow_redirects=True) as client:
        tasks = [
            _fetch_one(company, source, client, sem, force)
            for company in companies
            for source in sources
        ]
        flat = await asyncio.gather(*tasks)

    results: dict[str, CompanyResults] = {}
    i = 0
    for company in companies:
        per_company: CompanyResults = {}
        for source in sources:
            per_company[source.name] = flat[i]
            i += 1
        results[company.id] = per_company
    return results


def collect(companies: list[Company], force: bool = False) -> dict[str, CompanyResults]:
    """Sync wrapper for Streamlit."""
    return asyncio.run(collect_async(companies, force=force))


def trend_series(company: Company, results: CompanyResults) -> dict[str, list[float]]:
    """Sparkline data per company: natural time series where a source provides one,
    snapshot history otherwise."""
    series: dict[str, list[float]] = {}
    gh = results.get("github")
    if gh and gh.series.get("commits_per_week"):
        series["commits_per_week"] = gh.series["commits_per_week"]
    news = results.get("news")
    if news and news.series.get("mentions_per_day"):
        series["mentions_per_day"] = news.series["mentions_per_day"]
    # snapshot-derived trends (accumulate across refreshes)
    stars = db.get_snapshot_series(company.id, "github", "stars")
    if len(stars) >= 2:
        series["stars_history"] = stars
    jobs = db.get_snapshot_series(company.id, "jobs", "job_count")
    if len(jobs) >= 2:
        series["jobs_history"] = jobs
    return series
