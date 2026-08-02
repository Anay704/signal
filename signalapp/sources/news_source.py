"""Press mentions in the last 30 days via Google News RSS (no key needed)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from time import mktime
from urllib.parse import quote

import feedparser
import httpx

from ..models import Company, SourceResult
from .base import DataSource

RSS_URL = "https://news.google.com/rss/search?q={query}&hl=en-US&gl=US&ceid=US:en"


class NewsSource(DataSource):
    name = "news"
    label = "News"

    async def fetch(self, company: Company, client: httpx.AsyncClient) -> SourceResult:
        # Quote the name for precision; add the domain when we have one to disambiguate
        query = f'"{company.name}"'
        if company.domain:
            query += f" OR {company.domain}"
        url = RSS_URL.format(query=quote(query))
        try:
            resp = await client.get(url, timeout=20)
            resp.raise_for_status()
        except httpx.HTTPError as e:
            return self._err(f"news fetch failed: {e}")

        feed = feedparser.parse(resp.content)
        cutoff = datetime.now(timezone.utc) - timedelta(days=30)
        per_day = [0.0] * 30
        recent = []
        for entry in feed.entries:
            if not getattr(entry, "published_parsed", None):
                continue
            published = datetime.fromtimestamp(mktime(entry.published_parsed), tz=timezone.utc)
            if published < cutoff:
                continue
            days_ago = min(29, (datetime.now(timezone.utc) - published).days)
            per_day[29 - days_ago] += 1
            recent.append({
                "title": entry.get("title", ""),
                "link": entry.get("link", ""),
                "published": published.isoformat(),
            })

        return self._ok(
            metrics={"mentions_30d": len(recent)},
            series={"mentions_per_day": per_day},
            raw={"articles": recent[:20]},
        )
