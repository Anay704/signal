# 📡 Signal

A startup intelligence dashboard. Tracks early-stage companies across five
signals — hiring velocity, GitHub growth, funding, Product Hunt launches, and
press mentions — normalizes them to 0-100, and scores every company against a
configurable investment thesis.

Built with Python, Streamlit, SQLite, httpx, and the Anthropic SDK.

## Features

- **Company input** — pull from `seeds.yaml` or paste a list (`Name, domain, org/repo`)
- **Async pipeline** — all signals fetched concurrently with httpx, cached in
  SQLite with a 24-hour TTL (force-refresh available)
- **Thesis config** — sidebar sliders set per-signal weights (auto-normalized)
  plus stage / sector / headcount filters
- **Scoring engine** — percentile ranking within the cohort for volume metrics,
  exponential decay for recency metrics; missing signals redistribute their
  weight instead of dragging the score down
- **Dashboard** — sortable table with score bars and sparklines; click a row
  for a detail page with all raw signals and a one-paragraph Claude assessment
- **Export** — cohort CSV and a shareable one-pager PDF per company

## Setup

```bash
cd signal
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # then fill in whatever keys you have
streamlit run app.py
```

**Every API key is optional.** GitHub (unauthenticated, 60 req/hr) and Google
News RSS work with zero keys, so the app is useful out of the box. Each key
you add unlocks more:

| Key | Unlocks | Where to get it |
|---|---|---|
| `GITHUB_TOKEN` | 5000 req/hr GitHub rate limit | github.com/settings/tokens (no scopes needed) |
| `SERPAPI_KEY` | Hiring velocity (Google Jobs counts) | serpapi.com — free tier: 100 searches/mo |
| `PRODUCTHUNT_TOKEN` | Launch recency + votes | producthunt.com/v2/oauth/applications |
| `HARMONIC_API_KEY` | Funding rounds, stage, headcount | console.harmonic.ai |
| `ANTHROPIC_API_KEY` | AI company assessments | console.anthropic.com |

Sources with missing keys show as skipped in the sidebar's "Data sources"
expander; their weight is redistributed across available signals.

## How scoring works

1. Each source produces raw metrics per company (stars, job counts, days since
   last round, …).
2. **Volume metrics** (stars, commits, mentions, votes, funding $) are
   percentile-ranked *within the loaded cohort* — log-scaled where
   distributions are heavy-tailed. No magic thresholds; scores are relative.
3. **Recency metrics** (days since funding round / PH launch) use exponential
   decay: a round today ≈ 100, at the half-life (180d funding / 60d launch) = 50.
4. Sub-scores blend into five signals (hiring, github, funding, launch, news),
   which are combined using your sidebar weights. Signals with no data are
   excluded and the remaining weights renormalized.

Sparklines come from two places: natural time series (GitHub weekly commits,
news mentions per day) and **snapshot history** — every fetch appends numeric
metrics to a `snapshots` table, so trends for stars and job counts build up
across daily runs.

## How to add a new data source

Every source is a small adapter class. Three steps:

**1. Create `signalapp/sources/mysource.py`:**

```python
import httpx
from ..config import settings
from ..models import Company, SourceResult
from .base import DataSource

class MySource(DataSource):
    name = "mysource"          # unique key — used for caching & scoring
    label = "My Source"        # shown in the UI

    def available(self) -> bool:
        return settings.my_api_key is not None   # add the key to config.py

    def unavailable_reason(self) -> str:
        return "MY_API_KEY not set"

    async def fetch(self, company: Company, client: httpx.AsyncClient) -> SourceResult:
        try:
            resp = await client.get("https://api.example.com", params={"q": company.name})
            resp.raise_for_status()
        except httpx.HTTPError as e:
            return self._err(f"fetch failed: {e}")
        data = resp.json()
        return self._ok(
            metrics={"my_metric": data["value"]},          # numbers get snapshotted automatically
            series={"my_trend": data.get("history", [])},  # optional: sparkline data
            raw=data,                                      # shown on the detail page
        )
```

Rules: `fetch` must never raise — return `self._err(...)`. Numeric values in
`metrics` are automatically snapshotted for trend history. Blocking SDKs
(like PyGithub) should run via `asyncio.to_thread` — see `github_source.py`.

**2. Register it** in `signalapp/sources/__init__.py` by adding the class to
`ALL_SOURCES`.

**3. (Optional) Score it.** If the new metric should feed the composite score,
add a signal in `signalapp/scoring.py`: extend `SIGNALS` / `SIGNAL_LABELS` /
`DEFAULT_WEIGHTS`, and add a block in `score_cohort()` that turns your metric
into a 0-100 sub-score (use `_percentile` for volumes, `_decay` for recency).
The sidebar slider, weight normalization, CSV export, and PDF breakdown pick
it up automatically.

Caching and TTL come for free — the pipeline caches by `(company, source.name)`.

## Project structure

```
signal/
├── app.py                     # Streamlit dashboard (table, detail view, exports)
├── seeds.yaml                 # your tracked-company seed list
├── signalapp/
│   ├── config.py              # env vars, paths
│   ├── models.py              # Company, SourceResult, CompositeScore
│   ├── db.py                  # SQLite cache (TTL) + snapshot history
│   ├── pipeline.py            # async fetch orchestration
│   ├── scoring.py             # normalization + thesis weighting
│   ├── summarize.py           # Claude one-paragraph assessments
│   ├── export.py              # CSV + PDF one-pager
│   └── sources/               # one adapter per data source
│       ├── base.py            # DataSource ABC
│       ├── github_source.py   # PyGithub: stars, commits/wk, contributors, issues
│       ├── news_source.py     # Google News RSS, 30-day mentions
│       ├── jobs_source.py     # SerpAPI Google Jobs (hiring proxy)
│       ├── producthunt_source.py  # PH v2 GraphQL
│       └── funding_source.py  # Harmonic.ai enrichment
└── data/signal.db             # created on first run
```

## Troubleshooting

- **`ImportError: ... cryptography ... symbol not found` on import** (seen with
  the macOS system Python 3.9): the `cryptography` wheel is broken on some
  setups. It's only needed for GitHub *App* auth, which Signal doesn't use —
  `pip uninstall cryptography` inside the venv fixes it (PyJWT falls back
  gracefully). Or use Python 3.11+ where current wheels work.

## Notes & tradeoffs

- **Crunchbase**: their API is paywalled, so funding uses Harmonic (or seed
  metadata as fallback). A `CrunchbaseSource` drops in via the recipe above.
- **Apify instead of SerpAPI**: replace the request in `jobs_source.py` with a
  call to an Apify LinkedIn-jobs actor (`https://api.apify.com/v2/acts/<actor>/run-sync-get-dataset-items`).
- **Product Hunt search**: the v2 API can't search by name, so we guess the
  slug from the company name. Misses show as "no PH post found" rather than errors.
- **Hiring *velocity***: true velocity needs history. Job counts are
  snapshotted on every fetch, so after a few daily runs the detail page shows
  an "Open roles" trend; scoring currently uses the level, which you can
  extend to deltas via `db.get_snapshot_series`.
