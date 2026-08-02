"""GitHub signals via PyGithub: stars, weekly commits, contributors, open issues."""
from __future__ import annotations

import asyncio

import httpx
from github import Auth, Github, GithubException

from ..config import settings
from ..models import Company, SourceResult
from .base import DataSource


class GitHubSource(DataSource):
    name = "github"
    label = "GitHub"

    def available(self) -> bool:
        return True  # works unauthenticated (60 req/hr); token raises the limit

    async def fetch(self, company: Company, client: httpx.AsyncClient) -> SourceResult:
        if not company.github_repo:
            return self._err("no github_repo configured")
        # PyGithub is synchronous — run it off the event loop
        return await asyncio.to_thread(self._fetch_sync, company.github_repo)

    def _fetch_sync(self, repo_name: str) -> SourceResult:
        gh = Github(auth=Auth.Token(settings.github_token)) if settings.github_token else Github()
        try:
            repo = gh.get_repo(repo_name)
            metrics: dict = {
                "stars": repo.stargazers_count,
                "forks": repo.forks_count,
                "open_issues": repo.open_issues_count,
                "watchers": repo.subscribers_count,
            }
            series: dict = {}

            # 52 weeks of commit totals; GitHub may return None while it computes stats
            activity = repo.get_stats_commit_activity()
            if activity:
                weekly = [w.total for w in activity]
                series["commits_per_week"] = [float(x) for x in weekly[-26:]]
                metrics["commits_last_4w"] = sum(weekly[-4:])
                metrics["commits_last_52w"] = sum(weekly)

            try:
                metrics["contributors"] = repo.get_contributors().totalCount
            except GithubException:
                pass  # very large repos reject this endpoint

            return self._ok(metrics, series, raw={"full_name": repo.full_name, "description": repo.description})
        except GithubException as e:
            return self._err(f"GitHub error: {e.status} {getattr(e, 'data', '')}")
        except Exception as e:  # network, rate limit parsing, etc.
            return self._err(f"GitHub error: {e}")
        finally:
            gh.close()
