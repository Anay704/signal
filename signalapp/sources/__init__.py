"""Source registry. To add a new data source, see README → "How to add a new data source"."""
from .base import DataSource
from .github_source import GitHubSource
from .news_source import NewsSource
from .producthunt_source import ProductHuntSource
from .jobs_source import JobsSource
from .funding_source import FundingSource

ALL_SOURCES: list[type[DataSource]] = [
    GitHubSource,
    NewsSource,
    ProductHuntSource,
    JobsSource,
    FundingSource,
]


def build_sources() -> list[DataSource]:
    return [cls() for cls in ALL_SOURCES]
