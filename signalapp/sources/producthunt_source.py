"""Product Hunt launches via the v2 GraphQL API (needs PRODUCTHUNT_TOKEN).

The v2 API has no free-text search, so we look up the post by slug guess
(slugified company name). This finds most launches whose PH slug matches the
company name; add a `ph_slug` to seeds.yaml handling if you need overrides.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

import httpx

from ..config import settings
from ..models import Company, SourceResult
from .base import DataSource

API_URL = "https://api.producthunt.com/v2/api/graphql"

QUERY = """
query($slug: String!) {
  post(slug: $slug) {
    name
    tagline
    votesCount
    commentsCount
    createdAt
    url
  }
}
"""


class ProductHuntSource(DataSource):
    name = "producthunt"
    label = "Product Hunt"

    def available(self) -> bool:
        return settings.producthunt_token is not None

    def unavailable_reason(self) -> str:
        return "PRODUCTHUNT_TOKEN not set"

    async def fetch(self, company: Company, client: httpx.AsyncClient) -> SourceResult:
        slug = re.sub(r"[^a-z0-9]+", "-", company.name.lower()).strip("-")
        try:
            resp = await client.post(
                API_URL,
                json={"query": QUERY, "variables": {"slug": slug}},
                headers={"Authorization": f"Bearer {settings.producthunt_token}"},
                timeout=20,
            )
            resp.raise_for_status()
            data = resp.json()
        except httpx.HTTPError as e:
            return self._err(f"Product Hunt error: {e}")

        post = (data.get("data") or {}).get("post")
        if not post:
            return self._ok(metrics={"ph_votes": None, "ph_days_since_launch": None},
                            raw={"note": f"no PH post found for slug '{slug}'"})

        created = datetime.fromisoformat(post["createdAt"].replace("Z", "+00:00"))
        days_since = (datetime.now(timezone.utc) - created).days
        return self._ok(
            metrics={
                "ph_votes": post.get("votesCount"),
                "ph_comments": post.get("commentsCount"),
                "ph_days_since_launch": days_since,
            },
            raw=post,
        )
