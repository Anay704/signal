"""Scoring engine: normalize each signal to 0-100 across the cohort, apply
thesis weights, output a composite score with a per-signal breakdown.

Normalization strategy:
  - Volume metrics (stars, commits, mentions, jobs, votes, funding $) are
    percentile-ranked within the cohort (log-scaled where distributions are
    heavy-tailed) → robust to outliers, no magic constants.
  - Recency metrics (days since round / launch) use exponential decay so a
    fresh event scores near 100 regardless of cohort composition.
  - Missing signals score None and their weight is redistributed across the
    signals that do have data.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .models import Company, CompositeScore, SignalScore, SourceResult

SIGNALS = ["hiring", "github", "funding", "launch", "news"]

SIGNAL_LABELS = {
    "hiring": "Hiring velocity",
    "github": "GitHub growth",
    "funding": "Recent funding",
    "launch": "PH launch",
    "news": "Press mentions",
}

DEFAULT_WEIGHTS = {"hiring": 25, "github": 25, "funding": 25, "launch": 15, "news": 10}


@dataclass
class Thesis:
    weights: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_WEIGHTS))
    stages: list[str] = field(default_factory=list)      # empty = no filter
    sectors: list[str] = field(default_factory=list)
    headcount_range: tuple[int, int] = (0, 100_000)

    def passes_filters(self, company: Company, results: dict[str, SourceResult]) -> bool:
        funding = results.get("funding")
        stage = (funding.metrics.get("stage") if funding and funding.ok else None) or company.stage
        headcount = (funding.metrics.get("headcount") if funding and funding.ok else None) or company.headcount

        if self.stages and stage and stage not in self.stages:
            return False
        if self.sectors and company.sector and company.sector not in self.sectors:
            return False
        if headcount is not None:
            lo, hi = self.headcount_range
            if not (lo <= headcount <= hi):
                return False
        return True


def _percentile(values: list[float], v: float) -> float:
    """Rank of v within values, 0-100. Single-element cohorts score 50."""
    if len(values) <= 1:
        return 50.0
    below = sum(1 for x in values if x < v)
    equal = sum(1 for x in values if x == v)
    return 100.0 * (below + 0.5 * equal) / len(values)


def _log(v: float) -> float:
    return math.log1p(max(v, 0))


def _decay(days: float, half_life: float) -> float:
    """100 at day 0, 50 at the half-life, →0 as time passes."""
    return 100.0 * 0.5 ** (days / half_life)


def _metric(results: dict[str, SourceResult], source: str, key: str):
    r = results.get(source)
    if r and r.ok:
        v = r.metrics.get(key)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v)
    return None


def score_cohort(
    companies: list[Company],
    all_results: dict[str, dict[str, SourceResult]],
    thesis: Thesis,
) -> dict[str, CompositeScore]:
    """Score every company relative to the cohort."""
    # Gather cohort distributions once
    def cohort(source: str, key: str, transform=lambda x: x) -> dict[str, float]:
        out = {}
        for c in companies:
            v = _metric(all_results.get(c.id, {}), source, key)
            if v is not None:
                out[c.id] = transform(v)
        return out

    stars = cohort("github", "stars", _log)
    commits = cohort("github", "commits_last_4w")
    contributors = cohort("github", "contributors", _log)
    jobs = cohort("jobs", "job_count")
    mentions = cohort("news", "mentions_30d")
    votes = cohort("producthunt", "ph_votes", _log)
    funding_total = cohort("funding", "total_funding_usd", _log)

    scores: dict[str, CompositeScore] = {}
    for company in companies:
        results = all_results.get(company.id, {})
        parts: list[SignalScore] = []

        # --- hiring velocity ---
        hiring = None
        detail = ""
        if company.id in jobs:
            hiring = _percentile(list(jobs.values()), jobs[company.id])
            detail = f"{int(jobs[company.id])} open roles"
        parts.append(SignalScore("hiring", hiring, 0, detail))

        # --- github growth ---
        github = None
        detail = ""
        subs = []
        if company.id in stars:
            subs.append((0.4, _percentile(list(stars.values()), stars[company.id])))
        if company.id in commits:
            subs.append((0.4, _percentile(list(commits.values()), commits[company.id])))
        if company.id in contributors:
            subs.append((0.2, _percentile(list(contributors.values()), contributors[company.id])))
        if subs:
            wsum = sum(w for w, _ in subs)
            github = sum(w * s for w, s in subs) / wsum
            raw_stars = _metric(results, "github", "stars")
            raw_commits = _metric(results, "github", "commits_last_4w")
            detail = f"{int(raw_stars or 0):,}★, {int(raw_commits or 0)} commits/4w"
        parts.append(SignalScore("github", github, 0, detail))

        # --- recent funding ---
        funding = None
        detail = ""
        days = _metric(results, "funding", "days_since_last_round")
        subs = []
        if days is not None:
            subs.append((0.6, _decay(days, half_life=180)))
            detail = f"last round {int(days)}d ago"
        if company.id in funding_total:
            subs.append((0.4, _percentile(list(funding_total.values()), funding_total[company.id])))
        if subs:
            wsum = sum(w for w, _ in subs)
            funding = sum(w * s for w, s in subs) / wsum
        parts.append(SignalScore("funding", funding, 0, detail))

        # --- PH launch ---
        launch = None
        detail = ""
        days = _metric(results, "producthunt", "ph_days_since_launch")
        subs = []
        if days is not None:
            subs.append((0.6, _decay(days, half_life=60)))
            detail = f"launched {int(days)}d ago"
        if company.id in votes:
            subs.append((0.4, _percentile(list(votes.values()), votes[company.id])))
        if subs:
            wsum = sum(w for w, _ in subs)
            launch = sum(w * s for w, s in subs) / wsum
        parts.append(SignalScore("launch", launch, 0, detail))

        # --- press mentions ---
        news = None
        detail = ""
        if company.id in mentions:
            news = _percentile(list(mentions.values()), mentions[company.id])
            detail = f"{int(mentions[company.id])} mentions/30d"
        parts.append(SignalScore("news", news, 0, detail))

        # --- weighted composite, renormalizing over available signals ---
        available = [(p, thesis.weights.get(p.signal, 0)) for p in parts
                     if p.score is not None and thesis.weights.get(p.signal, 0) > 0]
        total = None
        if available:
            wsum = sum(w for _, w in available)
            total = sum(p.score * w for p, w in available) / wsum
            for p, w in available:
                p.weight = round(100 * w / wsum, 1)

        scores[company.id] = CompositeScore(company_id=company.id, total=total, parts=parts)

    return scores
