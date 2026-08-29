"""Source-grounded News and Knowledge provider boundaries."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
import re
import ssl
from typing import Callable, Protocol
from urllib.request import Request, urlopen
from xml.etree import ElementTree

import certifi

from neuralpal.proactive.domain import InterestProfile, KnowledgeItem, NewsItem
from neuralpal.proactive.news_topics import NEWS_TOPIC_ALIASES
from neuralpal.proactive.social_news import SocialTrendNewsProvider


class NewsProvider(Protocol):
    def fetch(self, profile: InterestProfile, *, now: datetime) -> list[NewsItem]: ...


class KnowledgeProvider(Protocol):
    def fetch(self, profile: InterestProfile, *, now: datetime) -> list[KnowledgeItem]: ...


def rank_news(
    items: list[NewsItem],
    *,
    profile: InterestProfile,
    seen_urls: set[str] | None = None,
    limit: int = 3,
) -> list[NewsItem]:
    seen = seen_urls or set()
    priorities = {value.casefold() for value in profile.priority_topics}
    interests = {value.casefold() for value in profile.interest_topics}
    avoided = {value.casefold() for value in profile.avoid_topics}

    def score(item: NewsItem) -> float:
        topic = item.topic.casefold()
        interest = 1.0 if topic in priorities else 0.75 if topic in interests else 0.35
        novelty = 0.0 if item.url in seen else item.novelty
        return (
            item.relevance * 0.21
            + item.importance * 0.18
            + item.freshness * 0.16
            + novelty * 0.12
            + item.source_quality * 0.13
            + interest * 0.10
            + (item.social_heat if item.source_kind != "publisher" else 0.5) * 0.10
        )

    eligible = [
        item for item in items
        if item.url.startswith(("https://", "http://"))
        and item.source.strip()
        and item.topic.casefold() not in avoided
    ]
    ranked = [item for item in sorted(eligible, key=lambda item: (-score(item), item.title.casefold())) if score(item) >= 0.52]
    target = max(0, min(limit, 3))
    selected: list[NewsItem] = []
    selected_topics: set[str] = set()
    publishers = [item for item in ranked if item.source_kind == "publisher"]
    social = [item for item in ranked if item.source_kind != "publisher"]

    def append_from(candidates: list[NewsItem], wanted: int) -> None:
        if wanted <= 0:
            return
        # Prefer new topics first, then fill from the hottest remaining rows.
        for require_new_topic in (True, False):
            for item in candidates:
                if item in selected:
                    continue
                if require_new_topic and item.topic.casefold() in selected_topics:
                    continue
                selected.append(item)
                selected_topics.add(item.topic.casefold())
                if sum(row.source_kind != "publisher" for row in selected) >= wanted:
                    return

    # With three slots, a healthy social feed gets two discovery-led stories.
    # One publisher-backed record remains as a factual anchor.  This makes the
    # user-visible mix predictable instead of letting high RSS source-quality
    # scores silently crowd social discovery out of the final brief.
    publisher_reserve = 1 if publishers and target else 0
    desired_social = min(2, len(social), max(0, target - publisher_reserve))
    append_from(social, desired_social)

    if publisher_reserve:
        publisher = next(
            (item for item in publishers if item.topic.casefold() not in selected_topics),
            publishers[0],
        )
        selected.append(publisher)
        selected_topics.add(publisher.topic.casefold())

    for require_new_topic in (True, False):
        for item in ranked:
            if item in selected:
                continue
            if require_new_topic and item.topic.casefold() in selected_topics:
                continue
            if item.source_kind != "publisher" and sum(row.source_kind != "publisher" for row in selected) >= 2:
                continue
            selected.append(item)
            selected_topics.add(item.topic.casefold())
            if len(selected) >= target:
                break
        if len(selected) >= target:
            break
    return selected


class MultiSourceNewsProvider:
    """Fetch publisher records and social heat signals concurrently."""

    def __init__(
        self,
        *,
        publisher: NewsProvider | None = None,
        social: NewsProvider | None = None,
    ) -> None:
        self.publisher = publisher or ExistingSourceNewsProvider()
        self.social = social or SocialTrendNewsProvider()

    def fetch(self, profile: InterestProfile, *, now: datetime) -> list[NewsItem]:
        rows: list[NewsItem] = []
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="morning-news") as pool:
            futures = [
                pool.submit(self.publisher.fetch, profile, now=now),
                pool.submit(self.social.fetch, profile, now=now),
            ]
            for future in as_completed(futures):
                try:
                    rows.extend(future.result())
                except Exception:
                    continue
        return rows


class ExistingSourceNewsProvider:
    """Collect real articles from a small, explicit set of trusted RSS feeds.

    Doubao is intentionally not used here: retrieval decides what actually
    happened, while the model may only narrate the selected source records.
    """

    _FEEDS = {
        "technology": (
            ("BBC News · Technology", "https://feeds.bbci.co.uk/news/technology/rss.xml", 0.94),
            ("Ars Technica", "https://feeds.arstechnica.com/arstechnica/index", 0.90),
        ),
        "business": (
            ("BBC News · Business", "https://feeds.bbci.co.uk/news/business/rss.xml", 0.94),
        ),
        "world": (
            ("BBC News · World", "https://feeds.bbci.co.uk/news/world/rss.xml", 0.94),
        ),
        "politics": (
            ("NPR · Politics", "https://feeds.npr.org/1014/rss.xml", 0.93),
        ),
        "health": (
            ("BBC News · Health", "https://feeds.bbci.co.uk/news/health/rss.xml", 0.94),
        ),
        "travel": (
            ("The New York Times · Travel", "https://rss.nytimes.com/services/xml/rss/nyt/Travel.xml", 0.94),
        ),
        "food": (
            ("The New York Times · Food", "https://rss.nytimes.com/services/xml/rss/nyt/DiningandWine.xml", 0.94),
        ),
        "science": (
            ("BBC News · Science & Environment", "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml", 0.94),
        ),
        "sports": (
            ("BBC Sport", "https://feeds.bbci.co.uk/sport/rss.xml", 0.94),
        ),
        "culture": (
            ("BBC News · Entertainment & Arts", "https://feeds.bbci.co.uk/news/entertainment_and_arts/rss.xml", 0.94),
        ),
        "education": (
            ("BBC News · Education", "https://feeds.bbci.co.uk/news/education/rss.xml", 0.93),
        ),
        "environment": (
            ("The Guardian · Environment", "https://www.theguardian.com/environment/rss", 0.92),
        ),
        "startups": (
            ("TechCrunch · Startups", "https://techcrunch.com/category/startups/feed/", 0.88),
        ),
    }
    _ALIASES = NEWS_TOPIC_ALIASES

    def __init__(self, *, fetch: Callable[[str], bytes] | None = None, timeout_seconds: float = 8.0) -> None:
        self._fetch = fetch or self._fetch_url
        self._timeout_seconds = max(1.0, min(float(timeout_seconds), 20.0))

    def fetch(self, profile: InterestProfile, *, now: datetime) -> list[NewsItem]:
        current = now if now.tzinfo is not None else now.replace(tzinfo=timezone.utc)
        categories = self._categories(profile)
        sources = [
            (category, name, url, quality)
            for category in categories
            for name, url, quality in self._FEEDS.get(category, ())
        ]
        rows_by_category: dict[str, list[NewsItem]] = {category: [] for category in categories}
        with ThreadPoolExecutor(max_workers=min(6, max(1, len(sources))), thread_name_prefix="morning-rss") as pool:
            futures = {
                pool.submit(self._read_feed, category, name, url, quality, current): category
                for category, name, url, quality in sources
            }
            for future in as_completed(futures):
                try:
                    rows_by_category[futures[future]].extend(future.result())
                except Exception:
                    continue

        selected: list[NewsItem] = []
        for category in categories:
            candidates = sorted(
                rows_by_category.get(category, []),
                key=lambda item: (
                    -(item.freshness + item.source_quality + item.importance),
                    item.title.casefold(),
                ),
            )
            if candidates:
                selected.append(candidates[0])
            if len(selected) == 3:
                break
        return selected

    def _categories(self, profile: InterestProfile) -> list[str]:
        avoided = {self._category(value) for value in profile.avoid_topics}
        ordered: list[str] = []
        for value in [*profile.priority_topics, *profile.interest_topics]:
            category = self._category(value)
            if category in self._FEEDS and category not in avoided and category not in ordered:
                ordered.append(category)
        for category in (
            "technology",
            "business",
            "world",
            "health",
            "travel",
            "food",
            "science",
            "sports",
            "culture",
            "education",
            "environment",
            "startups",
        ):
            if category not in avoided and category not in ordered:
                ordered.append(category)
        return ordered[:6]

    def _category(self, value: str) -> str:
        normalized = str(value or "").strip().casefold().replace("_", "-").replace(" ", "-")
        return self._ALIASES.get(normalized, normalized)

    def _read_feed(
        self,
        category: str,
        source: str,
        url: str,
        quality: float,
        now: datetime,
    ) -> list[NewsItem]:
        payload = self._fetch(url)
        root = ElementTree.fromstring(payload)
        rows: list[NewsItem] = []
        for node in root.iter():
            if _local_name(node.tag) not in {"item", "entry"}:
                continue
            title = _child_text(node, "title")
            link = _entry_link(node)
            if not title or not link.startswith(("https://", "http://")):
                continue
            summary = _plain_text(
                _child_text(node, "description")
                or _child_text(node, "summary")
                or _child_text(node, "content"),
                520,
            )
            published = _parse_rss_time(
                _child_text(node, "pubDate")
                or _child_text(node, "published")
                or _child_text(node, "updated")
            )
            age_hours = max(0.0, (now.astimezone(timezone.utc) - published).total_seconds() / 3600) if published else 72.0
            if age_hours > (24 * 14 if category in {"travel", "food"} else 24 * 7):
                continue
            rows.append(NewsItem(
                title=_plain_text(title, 300),
                source=source,
                published_at=published,
                url=link,
                summary=summary,
                topic=category,
                relevance=0.86,
                importance=0.78 if category in {"business", "world", "politics"} else 0.70,
                freshness=max(0.45, min(1.0, 1.0 - age_hours / (24 * 8))),
                novelty=0.86,
                source_quality=quality,
            ))
        return rows[:12]

    def _fetch_url(self, url: str) -> bytes:
        request = Request(url, headers={"User-Agent": "ShenzhouMorningBrief/1.0"})
        context = ssl.create_default_context(cafile=certifi.where())
        with urlopen(request, timeout=self._timeout_seconds, context=context) as response:
            return response.read(1_500_000)


class CuratedKnowledgeProvider:
    """Small source-backed educational catalog; never fabricates daily content."""

    _CATALOG = (
        KnowledgeItem(
            title="Evaluating model outputs",
            source="OpenAI Documentation",
            url="https://platform.openai.com/docs/guides/evals",
            topic="ai",
            estimated_read_time=5,
            why_relevant="用可重复评测代替只看几个示例，是可靠 AI 工程的基础。",
            summary="了解如何把行为目标写成评测数据与评分标准。",
        ),
        KnowledgeItem(
            title="Python data structures",
            source="Python Documentation",
            url="https://docs.python.org/3/tutorial/datastructures.html",
            topic="python",
            estimated_read_time=5,
            why_relevant="熟练选择列表、集合和字典会直接提高后续算法与工程课程效率。",
            summary="复习常用容器、推导式、排序与遍历模式。",
        ),
        KnowledgeItem(
            title="Git branching and merging",
            source="Pro Git",
            url="https://git-scm.com/book/en/v2/Git-Branching-Basic-Branching-and-Merging",
            topic="software-engineering",
            estimated_read_time=5,
            why_relevant="分支和合并是课程项目、实习和团队工程的日常基础。",
            summary="用一个短章节理解分支、切换与合并的核心模型。",
        ),
    )

    def fetch(self, profile: InterestProfile, *, now: datetime) -> list[KnowledgeItem]:
        del now
        avoided = {value.casefold() for value in profile.avoid_topics}
        priorities = [value.casefold() for value in profile.priority_topics]
        interests = [value.casefold() for value in profile.interest_topics]
        candidates = [item for item in self._CATALOG if item.topic.casefold() not in avoided]
        if not candidates:
            return []
        ordered_topics = [*priorities, *interests]
        if ordered_topics:
            candidates.sort(key=lambda item: (
                ordered_topics.index(item.topic.casefold())
                if item.topic.casefold() in ordered_topics
                else len(ordered_topics),
                item.title,
            ))
        return candidates[:1]


class EmptyNewsProvider:
    def fetch(self, profile: InterestProfile, *, now: datetime) -> list[NewsItem]:
        del profile, now
        return []


class EmptyKnowledgeProvider:
    def fetch(self, profile: InterestProfile, *, now: datetime) -> list[KnowledgeItem]:
        del profile, now
        return []


def news_source_catalog() -> dict[str, object]:
    """Expose configured sources without leaking credentials."""
    publisher_sources = [
        {
            "topic": topic,
            "name": name,
            "url": url,
            "kind": "publisher",
            "configured": True,
        }
        for topic, feeds in ExistingSourceNewsProvider._FEEDS.items()
        for name, url, _quality in feeds
    ]
    social = SocialTrendNewsProvider()
    return {
        "publishers": publisher_sources,
        "social": social.source_status,
        "policy": {
            "social_is_discovery_not_fact_authority": True,
            "requires_external_source_url": True,
            "max_social_items_per_brief": 2,
        },
    }


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child_text(node: ElementTree.Element, name: str) -> str:
    for child in node.iter():
        if child is node or _local_name(child.tag) != name:
            continue
        text = "".join(child.itertext()).strip()
        if text:
            return text
    return ""


def _entry_link(node: ElementTree.Element) -> str:
    for child in node.iter():
        if _local_name(child.tag) != "link":
            continue
        href = str(child.attrib.get("href") or "").strip()
        if href:
            return href
        if child.text and child.text.strip():
            return child.text.strip()
    return ""


def _plain_text(value: str, limit: int) -> str:
    without_markup = re.sub(r"<[^>]+>", " ", unescape(str(value or "")))
    return re.sub(r"\s+", " ", without_markup).strip()[:limit]


def _parse_rss_time(value: str) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        parsed = parsedate_to_datetime(raw) if "," in raw else datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


__all__ = [
    "CuratedKnowledgeProvider",
    "EmptyKnowledgeProvider",
    "EmptyNewsProvider",
    "ExistingSourceNewsProvider",
    "MultiSourceNewsProvider",
    "KnowledgeProvider",
    "NewsProvider",
    "news_source_catalog",
    "rank_news",
]
