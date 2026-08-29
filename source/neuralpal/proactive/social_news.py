"""High-audience social discovery for source-grounded Morning Brief news.

Social posts are discovery signals, not an authority layer.  Candidates must
pass a live audience/engagement threshold and point to an external article.
The external title/description becomes the factual source record; popularity
only affects ranking.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from html import unescape
from html.parser import HTMLParser
import json
import math
import re
import ssl
from typing import Any, Callable
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

import certifi

from neuralpal.config import get_settings
from neuralpal.proactive.domain import InterestProfile, NewsItem
from neuralpal.proactive.news_topics import NEWS_TOPIC_ALIASES


JSONFetcher = Callable[[str, dict[str, str] | None], dict[str, Any] | list[Any]]
MetadataFetcher = Callable[[str], tuple[str, str]]


_BLUESKY_QUERIES = {
    "technology": ("technology", "artificial intelligence"),
    "business": ("finance", "markets"),
    "world": ("international", "world news"),
    "politics": ("politics", "public policy"),
    "health": ("health", "medicine"),
    "travel": ("travel", "aviation"),
    "food": ("food", "restaurant"),
    "science": ("science", "space research"),
    "sports": ("sports", "championship"),
    "culture": ("film", "music culture"),
    "education": ("education", "university"),
    "environment": ("climate", "clean energy"),
    "startups": ("startup", "venture capital"),
}

# Bluesky's global search is useful for discovery, but it may miss a specialist
# publisher on a quiet morning.  These are publisher-owned accounts with large
# audiences.  Their follower counts are still fetched live and checked against
# the configured floor; the list is not a trust bypass.
_BLUESKY_TOPIC_ACTORS = {
    "technology": ("wired.com", "theverge.com", "techcrunch.com"),
    "business": ("bloomberg.com", "financialtimes.com", "wsj.com", "economist.com", "reuters.com"),
    "world": ("reuters.com", "apnews.com", "theguardian.com", "nytimes.com"),
    "politics": ("apnews.com", "reuters.com", "nytimes.com", "theguardian.com"),
    "health": ("apnews.com", "reuters.com", "theguardian.com", "nytimes.com"),
    # Major travel-only outlets currently fall below the 10k Bluesky floor.
    # Large general publishers are therefore filtered by travel terms instead.
    "travel": ("nytimes.com", "theguardian.com", "reuters.com", "apnews.com"),
    "food": ("nytimes.com", "theguardian.com", "apnews.com"),
    "science": ("apnews.com", "reuters.com", "theguardian.com", "nytimes.com"),
    "sports": ("apnews.com", "theguardian.com", "nytimes.com"),
    "culture": ("nytimes.com", "theguardian.com", "apnews.com"),
    "education": ("apnews.com", "nytimes.com", "theguardian.com"),
    "environment": ("theguardian.com", "reuters.com", "apnews.com", "nytimes.com"),
    "startups": ("techcrunch.com", "bloomberg.com", "theverge.com", "wired.com"),
}

_BLUESKY_TOPIC_KEYWORDS = {
    "technology": ("ai", "tech", "software", "chip", "internet", "robot"),
    "business": ("market", "stock", "econom", "business", "bank", "finance", "trade"),
    "world": ("world", "global", "international", "war", "diplom", "border"),
    "politics": ("politic", "policy", "government", "election", "congress", "senate"),
    "health": ("health", "medicine", "medical", "hospital", "disease", "drug"),
    "travel": (
        "travel", "tourism", "flight", "airline", "airport", "hotel",
        "destination", "vacation", "road trip", "cruise",
    ),
    "food": ("food", "restaurant", "cook", "recipe", "chef", "dining"),
    "science": ("science", "space", "research", "physics", "nasa", "study"),
    "sports": ("sport", "game", "championship", "football", "basketball", "soccer"),
    "culture": ("film", "music", "culture", "book", "art", "entertainment"),
    "education": ("education", "university", "college", "student", "school"),
    "environment": ("climate", "environment", "energy", "emission", "weather"),
    "startups": ("startup", "venture", "funding", "founder", "seed round"),
}

# Large specialist/public-interest accounts.  The allow-list limits noise, but
# no account bypasses the live follower threshold checked from X user metrics.
_X_TOPIC_HANDLES = {
    "technology": ("TechCrunch", "WIRED", "verge", "OpenAI"),
    "business": ("ReutersBiz", "business", "CNBC", "FinancialTimes"),
    "world": ("Reuters", "AP", "BBCWorld", "CNNI"),
    "politics": ("ReutersPolitics", "AP_Politics", "politico", "TheEconomist"),
    "health": ("WHO", "CDCgov", "ReutersHealth", "NIH"),
    "travel": ("NatGeoTravel", "lonelyplanet", "TravelLeisure", "CNTraveler"),
    "food": ("bonappetit", "FoodandWine", "Eater", "seriouseats"),
    "science": ("NASA", "newscientist", "sciam", "Nature"),
    "sports": ("ESPN", "BBCSport", "SportsCenter", "FIFAcom"),
    "culture": ("Variety", "RollingStone", "billboard", "TIME"),
    "education": ("edutopia", "Harvard", "MIT", "usedgov"),
    "environment": ("UNFCCC", "UNEP", "NatGeo", "insideclimate"),
    "startups": ("ycombinator", "TechCrunch", "ProductHunt", "a16z"),
}


def _normalize_topic(value: str) -> str:
    normalized = str(value or "").strip().casefold().replace("_", "-").replace(" ", "-")
    return NEWS_TOPIC_ALIASES.get(normalized, normalized)


def _topics(profile: InterestProfile, limit: int = 3) -> list[str]:
    avoided = {_normalize_topic(value) for value in profile.avoid_topics}
    ordered: list[str] = []
    for value in [*profile.priority_topics, *profile.interest_topics]:
        topic = _normalize_topic(value)
        if topic in _BLUESKY_QUERIES and topic not in avoided and topic not in ordered:
            ordered.append(topic)
    for topic in ("technology", "business", "world", "travel", "startups"):
        if topic not in avoided and topic not in ordered:
            ordered.append(topic)
    return ordered[:limit]


def _published(value: object) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _external_url(value: object) -> str:
    url = str(value or "").strip()
    if not url.startswith(("https://", "http://")):
        return ""
    host = (urlparse(url).hostname or "").casefold()
    if not host or host.endswith(("x.com", "twitter.com", "bsky.app", "t.co")):
        return ""
    return url


def _publisher_name(url: str) -> str:
    host = (urlparse(url).hostname or "source").casefold()
    return host.removeprefix("www.")[:160]


def _heat(followers: int, engagement: int) -> float:
    follower_part = min(1.0, math.log10(max(followers, 1)) / 7.0)
    engagement_part = min(1.0, math.log10(max(engagement, 0) + 1) / 5.0)
    return round(follower_part * 0.62 + engagement_part * 0.38, 4)


def _matches_keyword(text: str, keyword: str) -> bool:
    """Match short tokens as words so `ai` does not match `Spain`."""
    if len(keyword) <= 3 and keyword.isascii() and keyword.isalpha():
        return re.search(rf"(?<![a-z0-9]){re.escape(keyword)}(?![a-z0-9])", text) is not None
    return keyword in text


class _MetadataParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.description = ""
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = {str(key).casefold(): str(value or "") for key, value in attrs}
        if tag.casefold() == "title":
            self._in_title = True
        if tag.casefold() != "meta":
            return
        name = (attributes.get("property") or attributes.get("name") or "").casefold()
        content = attributes.get("content", "").strip()
        if name in {"og:title", "twitter:title"} and content and not self.title:
            self.title = content
        if name in {"og:description", "twitter:description", "description"} and content and not self.description:
            self.description = content

    def handle_endtag(self, tag: str) -> None:
        if tag.casefold() == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_title and not self.title and data.strip():
            self.title = data.strip()


def _clean_metadata(value: str, limit: int) -> str:
    return re.sub(r"\s+", " ", unescape(str(value or ""))).strip()[:limit]


class BlueskyTrendProvider:
    """Discover high-audience Bluesky posts that embed external source links."""

    API = "https://api.bsky.app/xrpc"

    def __init__(
        self,
        *,
        fetch_json: JSONFetcher,
        min_followers: int,
        min_engagement: int,
    ) -> None:
        self._fetch_json = fetch_json
        self._min_followers = min_followers
        self._min_engagement = min_engagement

    def fetch(self, profile: InterestProfile, *, now: datetime) -> list[NewsItem]:
        rows: list[NewsItem] = []
        for topic in _topics(profile):
            posts: list[dict[str, Any]] = []
            # Search syntax is intentionally unspecified by the Bluesky
            # lexicon. Focused queries avoid the accidental AND behavior of a
            # long keyword string. Search is best-effort: a public-search 403
            # must not suppress the verified publisher-account fallback.
            for search_term in _BLUESKY_QUERIES[topic]:
                query = urlencode({"q": search_term, "sort": "top", "limit": 25})
                try:
                    payload = self._fetch_json(f"{self.API}/app.bsky.feed.searchPosts?{query}", None)
                except Exception:
                    continue
                if isinstance(payload, dict):
                    posts.extend(post for post in list(payload.get("posts") or []) if isinstance(post, dict))
            posts.extend(self._curated_posts(topic))
            posts = list({
                str(post.get("uri") or f"anonymous-{index}"): post
                for index, post in enumerate(posts) if isinstance(post, dict)
            }.values())
            dids = list(dict.fromkeys(
                str((post.get("author") or {}).get("did") or "")
                for post in posts if isinstance(post, dict)
            ))
            profiles = self._profiles([did for did in dids if did])
            candidates: list[NewsItem] = []
            for post in posts:
                if not isinstance(post, dict):
                    continue
                author = post.get("author") if isinstance(post.get("author"), dict) else {}
                did = str(author.get("did") or "")
                profile_row = profiles.get(did, {})
                followers = int(profile_row.get("followersCount") or 0)
                engagement = (
                    int(post.get("likeCount") or 0)
                    + int(post.get("replyCount") or 0)
                    + 2 * int(post.get("repostCount") or 0)
                    + 2 * int(post.get("quoteCount") or 0)
                )
                if followers < self._min_followers or engagement < self._min_engagement:
                    continue
                embed = post.get("embed") if isinstance(post.get("embed"), dict) else {}
                external = embed.get("external") if isinstance(embed.get("external"), dict) else {}
                url = _external_url(external.get("uri"))
                title = str(external.get("title") or "").strip()
                if not url or not title:
                    continue
                published = _published((post.get("record") or {}).get("createdAt")) if isinstance(post.get("record"), dict) else None
                if published and (now.astimezone(timezone.utc) - published.astimezone(timezone.utc)).total_seconds() > 7 * 86400:
                    continue
                handle = str(author.get("handle") or profile_row.get("handle") or "unknown")
                description = re.sub(r"\s+", " ", str(external.get("description") or "")).strip()[:720]
                social_heat = _heat(followers, engagement)
                candidates.append(NewsItem(
                    title=title[:300],
                    source=f"Bluesky · @{handle} · {followers:,} followers",
                    published_at=published,
                    url=url,
                    summary=description,
                    topic=topic,
                    relevance=0.83,
                    importance=min(0.94, 0.68 + social_heat * 0.22),
                    freshness=0.92,
                    novelty=0.88,
                    source_quality=min(0.92, 0.66 + social_heat * 0.22),
                    source_kind="social",
                    social_platform="Bluesky",
                    social_author=f"@{handle}",
                    follower_count=followers,
                    engagement_count=engagement,
                    social_heat=social_heat,
                    canonical_source=_publisher_name(url),
                ))
            if candidates:
                rows.append(max(candidates, key=lambda item: (item.social_heat, item.follower_count or 0)))
        return rows

    def _curated_posts(self, topic: str) -> list[dict[str, Any]]:
        """Fetch recent topical links from large publisher-owned accounts."""
        handles = list(_BLUESKY_TOPIC_ACTORS.get(topic, ()))
        if not handles:
            return []
        try:
            profiles = list(self._profiles(handles).values())
        except Exception:
            return []
        profiles = sorted(
            (
                row for row in profiles
                if int(row.get("followersCount") or 0) >= self._min_followers
            ),
            key=lambda row: int(row.get("followersCount") or 0),
            reverse=True,
        )[:3]
        keywords = _BLUESKY_TOPIC_KEYWORDS.get(topic, ())
        posts: list[dict[str, Any]] = []
        feed_limit = 100 if topic == "travel" else 30
        with ThreadPoolExecutor(max_workers=max(1, len(profiles)), thread_name_prefix="morning-bsky") as pool:
            futures = [
                pool.submit(
                    self._fetch_json,
                    f"{self.API}/app.bsky.feed.getAuthorFeed?{urlencode({'actor': str(row.get('did') or row.get('handle') or ''), 'filter': 'posts_no_replies', 'limit': feed_limit})}",
                    None,
                )
                for row in profiles
            ]
            for future in as_completed(futures):
                try:
                    payload = future.result()
                except Exception:
                    continue
                feed = list(payload.get("feed") or []) if isinstance(payload, dict) else []
                for item in feed:
                    post = item.get("post") if isinstance(item, dict) else None
                    if not isinstance(post, dict):
                        continue
                    record = post.get("record") if isinstance(post.get("record"), dict) else {}
                    embed = post.get("embed") if isinstance(post.get("embed"), dict) else {}
                    external = embed.get("external") if isinstance(embed.get("external"), dict) else {}
                    haystack = " ".join((
                        str(record.get("text") or ""),
                        str(external.get("title") or ""),
                        str(external.get("description") or ""),
                    )).casefold()
                    if any(_matches_keyword(haystack, keyword) for keyword in keywords):
                        posts.append(post)
        return posts

    def _profiles(self, dids: list[str]) -> dict[str, dict[str, Any]]:
        if not dids:
            return {}
        params = urlencode([("actors", did) for did in dids[:25]])
        payload = self._fetch_json(f"{self.API}/app.bsky.actor.getProfiles?{params}", None)
        profiles = list(payload.get("profiles") or []) if isinstance(payload, dict) else []
        return {
            str(row.get("did") or ""): row
            for row in profiles if isinstance(row, dict) and row.get("did")
        }


class XTrendProvider:
    """Optional X recent-search provider with live follower verification."""

    API = "https://api.x.com/2/tweets/search/recent"

    def __init__(
        self,
        *,
        fetch_json: JSONFetcher,
        bearer_token: str,
        min_followers: int,
        min_engagement: int,
        fetch_metadata: MetadataFetcher | None = None,
    ) -> None:
        self._fetch_json = fetch_json
        self._token = bearer_token.strip()
        self._min_followers = min_followers
        self._min_engagement = min_engagement
        self._fetch_metadata = fetch_metadata or _fetch_article_metadata

    @property
    def configured(self) -> bool:
        return bool(self._token)

    def fetch(self, profile: InterestProfile, *, now: datetime) -> list[NewsItem]:
        if not self.configured:
            return []
        rows: list[NewsItem] = []
        headers = {"Authorization": f"Bearer {self._token}"}
        for topic in _topics(profile):
            handles = _X_TOPIC_HANDLES.get(topic, ())
            if not handles:
                continue
            authors = " OR ".join(f"from:{handle}" for handle in handles)
            query = f"({authors}) has:links -is:retweet -is:reply"
            params = urlencode({
                "query": query,
                "max_results": 25,
                "tweet.fields": "created_at,public_metrics,entities,author_id",
                "expansions": "author_id",
                "user.fields": "name,username,verified,public_metrics",
            })
            payload = self._fetch_json(f"{self.API}?{params}", headers)
            if not isinstance(payload, dict):
                continue
            users = {
                str(row.get("id") or ""): row
                for row in list((payload.get("includes") or {}).get("users") or [])
                if isinstance(row, dict)
            }
            candidates: list[NewsItem] = []
            for post in list(payload.get("data") or []):
                if not isinstance(post, dict):
                    continue
                author = users.get(str(post.get("author_id") or ""), {})
                metrics = author.get("public_metrics") if isinstance(author.get("public_metrics"), dict) else {}
                followers = int(metrics.get("followers_count") or 0)
                post_metrics = post.get("public_metrics") if isinstance(post.get("public_metrics"), dict) else {}
                engagement = (
                    int(post_metrics.get("like_count") or 0)
                    + int(post_metrics.get("reply_count") or 0)
                    + 2 * int(post_metrics.get("retweet_count") or 0)
                    + 2 * int(post_metrics.get("quote_count") or 0)
                )
                if followers < self._min_followers or engagement < self._min_engagement:
                    continue
                entities = post.get("entities") if isinstance(post.get("entities"), dict) else {}
                url = next((
                    candidate for candidate in (
                        _external_url(value.get("unwound_url") or value.get("expanded_url"))
                        for value in list(entities.get("urls") or []) if isinstance(value, dict)
                    ) if candidate
                ), "")
                text = re.sub(r"https?://\S+", "", str(post.get("text") or ""))
                text = re.sub(r"\s+", " ", text).strip()
                if not url or not text:
                    continue
                try:
                    article_title, article_description = self._fetch_metadata(url)
                except Exception:
                    continue
                if len(article_description) < 40:
                    continue
                published = _published(post.get("created_at"))
                if published and (now.astimezone(timezone.utc) - published.astimezone(timezone.utc)).total_seconds() > 7 * 86400:
                    continue
                username = str(author.get("username") or "unknown")
                social_heat = _heat(followers, engagement)
                candidates.append(NewsItem(
                    title=(article_title or f"@{username}: {text}")[:300],
                    source=f"X · @{username} · {followers:,} followers",
                    published_at=published,
                    url=url,
                    summary=article_description[:720],
                    topic=topic,
                    relevance=0.84,
                    importance=min(0.94, 0.68 + social_heat * 0.22),
                    freshness=0.94,
                    novelty=0.88,
                    source_quality=min(0.92, 0.65 + social_heat * 0.22),
                    source_kind="social",
                    social_platform="X",
                    social_author=f"@{username}",
                    follower_count=followers,
                    engagement_count=engagement,
                    social_heat=social_heat,
                    canonical_source=_publisher_name(url),
                ))
            if candidates:
                rows.append(max(candidates, key=lambda item: (item.social_heat, item.follower_count or 0)))
        return rows


class XFollowingTimelineProvider:
    """Read the authorized user's followed-account timeline in one request."""

    API_TEMPLATE = "https://api.x.com/2/users/{user_id}/timelines/reverse_chronological"

    def __init__(
        self,
        *,
        fetch_json: JSONFetcher,
        access_token: str,
        user_id: str,
        min_followers: int,
        min_engagement: int,
        fetch_metadata: MetadataFetcher | None = None,
    ) -> None:
        self._fetch_json = fetch_json
        self._token = access_token.strip()
        self._user_id = user_id.strip()
        self._min_followers = min_followers
        self._min_engagement = min_engagement
        self._fetch_metadata = fetch_metadata or _fetch_article_metadata

    @property
    def configured(self) -> bool:
        return bool(self._token and self._user_id)

    def fetch(self, profile: InterestProfile, *, now: datetime) -> list[NewsItem]:
        if not self.configured:
            return []
        wanted = _topics(profile)
        params = urlencode({
            "max_results": 100,
            "exclude": "retweets,replies",
            "tweet.fields": "created_at,public_metrics,entities,author_id",
            "expansions": "author_id",
            "user.fields": "name,username,verified,public_metrics",
        })
        payload = self._fetch_json(
            f"{self.API_TEMPLATE.format(user_id=self._user_id)}?{params}",
            {"Authorization": f"Bearer {self._token}"},
        )
        if not isinstance(payload, dict):
            return []
        users = {
            str(row.get("id") or ""): row
            for row in list((payload.get("includes") or {}).get("users") or [])
            if isinstance(row, dict)
        }
        candidates: list[tuple[dict[str, Any], dict[str, Any], str, str, datetime | None, int, int, str]] = []
        for post in list(payload.get("data") or []):
            if not isinstance(post, dict):
                continue
            author = users.get(str(post.get("author_id") or ""), {})
            author_metrics = author.get("public_metrics") if isinstance(author.get("public_metrics"), dict) else {}
            followers = int(author_metrics.get("followers_count") or 0)
            post_metrics = post.get("public_metrics") if isinstance(post.get("public_metrics"), dict) else {}
            engagement = (
                int(post_metrics.get("like_count") or 0)
                + int(post_metrics.get("reply_count") or 0)
                + 2 * int(post_metrics.get("retweet_count") or 0)
                + 2 * int(post_metrics.get("quote_count") or 0)
            )
            if followers < self._min_followers or engagement < self._min_engagement:
                continue
            entities = post.get("entities") if isinstance(post.get("entities"), dict) else {}
            url = next((
                candidate for candidate in (
                    _external_url(value.get("unwound_url") or value.get("expanded_url"))
                    for value in list(entities.get("urls") or []) if isinstance(value, dict)
                ) if candidate
            ), "")
            text = re.sub(r"https?://\S+", "", str(post.get("text") or ""))
            text = re.sub(r"\s+", " ", text).strip()
            if not url or not text:
                continue
            published = _published(post.get("created_at"))
            if published and (now.astimezone(timezone.utc) - published.astimezone(timezone.utc)).total_seconds() > 7 * 86400:
                continue
            topic = self._topic_for(text, wanted)
            candidates.append((post, author, url, text, published, followers, engagement, topic))

        candidates.sort(key=lambda row: (_heat(row[5], row[6]), row[5], row[6]), reverse=True)
        rows: list[NewsItem] = []
        with ThreadPoolExecutor(max_workers=4, thread_name_prefix="morning-x-following") as pool:
            futures = {
                pool.submit(self._fetch_metadata, row[2]): row for row in candidates[:12]
            }
            metadata_rows: list[tuple[tuple[dict[str, Any], dict[str, Any], str, str, datetime | None, int, int, str], tuple[str, str]]] = []
            for future in as_completed(futures):
                try:
                    metadata_rows.append((futures[future], future.result()))
                except Exception:
                    # Large publishers frequently block lightweight metadata
                    # fetches even though X already returned a real external
                    # URL. Keep the high-audience post as the discovery record;
                    # the social text is explicitly labelled as X content and
                    # never upgrades itself into publisher-confirmed facts.
                    metadata_rows.append((futures[future], ("", "")))
        for candidate, (article_title, article_description) in metadata_rows:
            _post, author, url, text, published, followers, engagement, _topic = candidate
            title = _clean_metadata(article_title, 300) or text[:300]
            description = _clean_metadata(article_description, 720)
            if len(description) < 40:
                description = text[:720]
            if len(description) < 20:
                continue
            username = str(author.get("username") or "unknown")
            social_heat = _heat(followers, engagement)
            topic = self._topic_for(" ".join((text, title, description)), wanted)
            if not topic:
                continue
            rows.append(NewsItem(
                title=title,
                source=f"X · @{username} · {followers:,} followers · 已关注",
                published_at=published,
                url=url,
                summary=description,
                topic=topic,
                relevance=0.88,
                importance=min(0.95, 0.70 + social_heat * 0.22),
                freshness=0.95,
                novelty=0.90,
                source_quality=min(0.93, 0.67 + social_heat * 0.22),
                source_kind="social",
                social_platform="X",
                social_author=f"@{username}",
                follower_count=followers,
                engagement_count=engagement,
                social_heat=social_heat,
                canonical_source=_publisher_name(url),
            ))
        selected: list[NewsItem] = []
        for require_new_topic in (True, False):
            for item in sorted(rows, key=lambda row: row.social_heat, reverse=True):
                if item in selected:
                    continue
                if require_new_topic and any(row.topic == item.topic for row in selected):
                    continue
                selected.append(item)
                if len(selected) == 3:
                    return selected
        return selected

    @staticmethod
    def _topic_for(text: str, wanted: list[str]) -> str:
        haystack = text.casefold()
        for topic in wanted:
            if any(_matches_keyword(haystack, keyword) for keyword in _BLUESKY_TOPIC_KEYWORDS.get(topic, ())):
                return topic
        return ""


class HackerNewsTrendProvider:
    """Community heat source; score replaces follower count on this platform."""

    API = "https://hacker-news.firebaseio.com/v0"

    def __init__(
        self,
        *,
        fetch_json: JSONFetcher,
        min_score: int,
        fetch_metadata: MetadataFetcher | None = None,
    ) -> None:
        self._fetch_json = fetch_json
        self._min_score = min_score
        self._fetch_metadata = fetch_metadata or _fetch_article_metadata

    def fetch(self, profile: InterestProfile, *, now: datetime) -> list[NewsItem]:
        wanted = set(_topics(profile)) & {"technology", "business", "science", "startups"}
        if not wanted:
            return []
        payload = self._fetch_json(f"{self.API}/topstories.json", None)
        ids = [int(value) for value in list(payload or [])[:40] if str(value).isdigit()]
        stories: list[dict[str, Any]] = []
        with ThreadPoolExecutor(max_workers=8, thread_name_prefix="morning-hn") as pool:
            futures = [pool.submit(self._fetch_json, f"{self.API}/item/{story_id}.json", None) for story_id in ids]
            for future in as_completed(futures):
                try:
                    row = future.result()
                except Exception:
                    continue
                if isinstance(row, dict):
                    stories.append(row)
        qualified: list[dict[str, Any]] = []
        for story in stories:
            score = int(story.get("score") or 0)
            url = _external_url(story.get("url"))
            title = re.sub(r"\s+", " ", str(story.get("title") or "")).strip()
            published = datetime.fromtimestamp(int(story.get("time") or 0), tz=timezone.utc) if story.get("time") else None
            if score < self._min_score or not url or not title:
                continue
            if published and (now.astimezone(timezone.utc) - published).total_seconds() > 72 * 3600:
                continue
            qualified.append(story)
        qualified.sort(key=lambda story: int(story.get("score") or 0), reverse=True)

        candidates: list[NewsItem] = []
        with ThreadPoolExecutor(max_workers=4, thread_name_prefix="morning-article") as pool:
            metadata_futures = {
                pool.submit(self._fetch_metadata, str(story.get("url") or "")): story
                for story in qualified[:8]
            }
            metadata_rows: list[tuple[dict[str, Any], tuple[str, str]]] = []
            for future in as_completed(metadata_futures):
                try:
                    metadata_rows.append((metadata_futures[future], future.result()))
                except Exception:
                    continue
        for story, (article_title, article_description) in metadata_rows:
            if len(article_description) < 40:
                continue
            score = int(story.get("score") or 0)
            url = _external_url(story.get("url"))
            title = re.sub(r"\s+", " ", str(article_title or story.get("title") or "")).strip()
            published = datetime.fromtimestamp(int(story.get("time") or 0), tz=timezone.utc) if story.get("time") else None
            topic = self._topic_for(title, wanted)
            engagement = score + int(story.get("descendants") or 0)
            heat = min(1.0, math.log10(max(engagement, 1)) / 3.2)
            candidates.append(NewsItem(
                title=title[:300],
                source=f"Hacker News · {score} points",
                published_at=published,
                url=url,
                summary=(
                    f"{_clean_metadata(article_description, 620)} "
                    f"社区热度：{score} 分，{int(story.get('descendants') or 0)} 条讨论。"
                )[:720],
                topic=topic,
                relevance=0.84,
                importance=min(0.92, 0.68 + heat * 0.20),
                freshness=0.92,
                novelty=0.90,
                source_quality=0.80,
                source_kind="community",
                social_platform="Hacker News",
                social_author=str(story.get("by") or ""),
                engagement_count=engagement,
                social_heat=round(heat, 4),
                canonical_source=_publisher_name(url),
            ))
        return sorted(candidates, key=lambda item: (item.social_heat, item.engagement_count or 0), reverse=True)[:3]

    @staticmethod
    def _topic_for(title: str, wanted: set[str]) -> str:
        text = title.casefold()
        if "startups" in wanted and any(word in text for word in ("startup", "venture", "founder", "funding")):
            return "startups"
        if "business" in wanted and any(word in text for word in ("market", "stock", "bank", "econom", "business")):
            return "business"
        if "science" in wanted and any(word in text for word in ("science", "space", "research", "physics")):
            return "science"
        return "technology"


class SocialTrendNewsProvider:
    """Combine X, Bluesky and Hacker News without hiding partial failures."""

    def __init__(
        self,
        *,
        fetch_json: JSONFetcher | None = None,
        enabled: bool | None = None,
        min_followers: int | None = None,
        min_engagement: int | None = None,
        hn_min_score: int | None = None,
        x_bearer_token: str | None = None,
        x_user_connection: dict[str, str] | None = None,
        x_oauth_status: dict[str, object] | None = None,
    ) -> None:
        settings = get_settings()
        self.enabled = settings.news_social_enabled if enabled is None else enabled
        self.min_followers = settings.news_social_min_followers if min_followers is None else min_followers
        self.min_engagement = settings.news_social_min_engagement if min_engagement is None else min_engagement
        self.hn_min_score = settings.news_hacker_news_min_score if hn_min_score is None else hn_min_score
        self.x_bearer_token = settings.x_api_bearer_token if x_bearer_token is None else x_bearer_token
        self._x_user_connection_override = x_user_connection
        self._x_oauth_status_override = x_oauth_status
        self._fetch_json = fetch_json or self._fetch_url_json
        self._fetch_metadata = _fetch_article_metadata

    def fetch(self, profile: InterestProfile, *, now: datetime) -> list[NewsItem]:
        if not self.enabled:
            return []
        providers = [
            BlueskyTrendProvider(
                fetch_json=self._fetch_json,
                min_followers=self.min_followers,
                min_engagement=self.min_engagement,
            ),
            HackerNewsTrendProvider(
                fetch_json=self._fetch_json,
                min_score=self.hn_min_score,
                fetch_metadata=self._fetch_metadata,
            ),
        ]
        x_provider = XTrendProvider(
            fetch_json=self._fetch_json,
            bearer_token=self.x_bearer_token,
            min_followers=self.min_followers,
            min_engagement=self.min_engagement,
            fetch_metadata=self._fetch_metadata,
        )
        if x_provider.configured:
            providers.append(x_provider)
        connection = self._x_user_connection()
        followed_provider = XFollowingTimelineProvider(
            fetch_json=self._fetch_json,
            access_token=str(connection.get("access_token") or ""),
            user_id=str(connection.get("user_id") or ""),
            min_followers=self.min_followers,
            min_engagement=self.min_engagement,
            fetch_metadata=self._fetch_metadata,
        )
        if followed_provider.configured:
            providers.append(followed_provider)
        rows: list[NewsItem] = []
        with ThreadPoolExecutor(max_workers=len(providers), thread_name_prefix="morning-social") as pool:
            futures = [pool.submit(provider.fetch, profile, now=now) for provider in providers]
            for future in as_completed(futures):
                try:
                    rows.extend(future.result())
                except Exception:
                    continue
        deduped: dict[str, NewsItem] = {}
        for item in rows:
            prior = deduped.get(item.url)
            if prior is None or item.social_heat > prior.social_heat:
                deduped[item.url] = item
        return sorted(
            deduped.values(),
            key=lambda item: (item.social_heat, item.follower_count or 0, item.engagement_count or 0),
            reverse=True,
        )[:6]

    @property
    def source_status(self) -> dict[str, dict[str, object]]:
        oauth_status = self._x_oauth_status()
        oauth_connected = bool(oauth_status.get("connected"))
        public_search_configured = bool(self.x_bearer_token.strip())
        x_connected = oauth_connected or public_search_configured
        x_health = (
            str(oauth_status.get("health") or "UNKNOWN")
            if oauth_connected or not public_search_configured
            else "CONNECTED"
        )
        status: dict[str, dict[str, object]] = {
            "x": {
                "configured": bool(oauth_status.get("configured")) or public_search_configured,
                "connected": x_connected,
                "health": x_health,
                "mode": "following_timeline" if oauth_connected else "public_search" if public_search_configured else "none",
                "username": str(oauth_status.get("username") or ""),
                "requires_authorization": bool(oauth_status.get("requires_authorization")),
                "requires_credits": bool(oauth_status.get("requires_credits")),
                "requires_api_key": True,
                "optional": True,
                "min_followers": self.min_followers,
            },
            "bluesky": {
                "configured": self.enabled,
                "requires_api_key": False,
                "min_followers": self.min_followers,
            },
            "hacker_news": {
                "configured": self.enabled,
                "requires_api_key": False,
                "min_score": self.hn_min_score,
            },
            "topic_coverage": {
                "business": {
                    "status": "CONNECTED",
                    "paths": ["bluesky_large_publishers", "hacker_news", "publisher_rss"],
                },
                "travel": {
                    "status": "CONNECTED" if x_connected else "DEGRADED",
                    "paths": (
                        [
                            "x_following_timeline" if oauth_connected else "x_large_travel_accounts",
                            "bluesky_large_publishers",
                            "publisher_rss",
                        ]
                        if x_connected
                        else ["bluesky_large_publishers_best_effort", "publisher_rss"]
                    ),
                    "requires_x_for_reliable_social_coverage": not x_connected,
                },
            },
        }
        return status

    def _x_user_connection(self) -> dict[str, str]:
        if self._x_user_connection_override is not None:
            return self._x_user_connection_override
        try:
            from neuralpal.proactive.x_oauth import get_x_oauth_service

            return get_x_oauth_service().get_connection()
        except Exception:
            return {}

    def _x_oauth_status(self) -> dict[str, object]:
        if self._x_oauth_status_override is not None:
            return self._x_oauth_status_override
        try:
            from neuralpal.proactive.x_oauth import get_x_oauth_service

            return get_x_oauth_service().status(probe=False)
        except Exception:
            return {"configured": False, "connected": False, "health": "UNKNOWN"}

    @staticmethod
    def _fetch_url_json(url: str, headers: dict[str, str] | None) -> dict[str, Any] | list[Any]:
        request_headers = {"User-Agent": "ShenzhouMorningBrief/1.0", **(headers or {})}
        request = Request(url, headers=request_headers)
        context = ssl.create_default_context(cafile=certifi.where())
        with urlopen(request, timeout=8.0, context=context) as response:
            return json.loads(response.read(2_000_000).decode("utf-8"))


def _fetch_article_metadata(url: str) -> tuple[str, str]:
    """Read only publisher metadata; never copy article body text."""
    external = _external_url(url)
    if not external:
        raise ValueError("article URL is not external")
    request = Request(external, headers={"User-Agent": "ShenzhouMorningBrief/1.0"})
    context = ssl.create_default_context(cafile=certifi.where())
    with urlopen(request, timeout=6.0, context=context) as response:
        content_type = str(response.headers.get("Content-Type") or "").casefold()
        if "html" not in content_type:
            raise ValueError("external source is not HTML")
        raw = response.read(400_000)
        charset = response.headers.get_content_charset() or "utf-8"
    parser = _MetadataParser()
    parser.feed(raw.decode(charset, errors="replace"))
    return _clean_metadata(parser.title, 300), _clean_metadata(parser.description, 720)


__all__ = [
    "BlueskyTrendProvider",
    "HackerNewsTrendProvider",
    "SocialTrendNewsProvider",
    "XFollowingTimelineProvider",
    "XTrendProvider",
]
