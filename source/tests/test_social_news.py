from __future__ import annotations

from datetime import datetime, timezone

from neuralpal.proactive.domain import InterestProfile, NewsItem
from neuralpal.proactive.providers import rank_news
from neuralpal.proactive.social_news import (
    BlueskyTrendProvider,
    HackerNewsTrendProvider,
    SocialTrendNewsProvider,
    XFollowingTimelineProvider,
    XTrendProvider,
)


NOW = datetime(2026, 8, 28, 18, tzinfo=timezone.utc)


def test_bluesky_enforces_live_ten_thousand_follower_floor_and_external_link() -> None:
    def fetch(url: str, _headers: dict[str, str] | None):
        if "searchPosts" in url:
            return {"posts": [
                {
                    "author": {"did": "did:small", "handle": "small.example"},
                    "record": {"createdAt": "2026-08-28T17:00:00Z"},
                    "embed": {"external": {"uri": "https://example.com/small", "title": "Small", "description": "small"}},
                    "likeCount": 100,
                    "replyCount": 10,
                    "repostCount": 20,
                    "quoteCount": 0,
                },
                {
                    "author": {"did": "did:large", "handle": "large.example"},
                    "record": {"createdAt": "2026-08-28T17:10:00Z"},
                    "embed": {"external": {"uri": "https://finance.example.com/story", "title": "Markets move", "description": "Source-backed summary"}},
                    "likeCount": 20,
                    "replyCount": 3,
                    "repostCount": 5,
                    "quoteCount": 1,
                },
                {
                    "author": {"did": "did:nolink", "handle": "nolink.example"},
                    "record": {"createdAt": "2026-08-28T17:20:00Z"},
                    "likeCount": 900,
                    "replyCount": 50,
                    "repostCount": 100,
                    "quoteCount": 10,
                },
            ]}
        if "getProfiles" in url:
            return {"profiles": [
                {"did": "did:small", "followersCount": 9_999},
                {"did": "did:large", "followersCount": 250_000},
                {"did": "did:nolink", "followersCount": 2_000_000},
            ]}
        raise AssertionError(url)

    provider = BlueskyTrendProvider(fetch_json=fetch, min_followers=10_000, min_engagement=10)
    rows = provider.fetch(InterestProfile(priority_topics=["business"]), now=NOW)

    assert rows
    assert all(row.follower_count is not None and row.follower_count >= 10_000 for row in rows)
    assert all(row.url.startswith("https://") and "bsky.app" not in row.url for row in rows)
    assert {row.social_author for row in rows} == {"@large.example"}


def test_bluesky_curated_large_finance_account_fills_global_search_gap() -> None:
    def fetch(url: str, _headers: dict[str, str] | None):
        if "searchPosts" in url:
            return {"posts": []}
        if "getProfiles" in url:
            return {"profiles": [{
                "did": "did:plc:bloomberg",
                "handle": "bloomberg.com",
                "followersCount": 490_000,
            }]}
        if "getAuthorFeed" in url:
            return {"feed": [{"post": {
                "uri": "at://did:plc:bloomberg/post/1",
                "author": {"did": "did:plc:bloomberg", "handle": "bloomberg.com"},
                "record": {
                    "createdAt": "2026-08-28T17:00:00Z",
                    "text": "Markets and banks are reacting to a new trade policy.",
                },
                "embed": {"external": {
                    "uri": "https://finance.example.com/market-policy",
                    "title": "Markets react to trade policy",
                    "description": "A source-backed description of the market response and the affected financial institutions.",
                }},
                "likeCount": 25,
                "replyCount": 3,
                "repostCount": 8,
                "quoteCount": 2,
            }}]}
        raise AssertionError(url)

    provider = BlueskyTrendProvider(fetch_json=fetch, min_followers=10_000, min_engagement=10)
    rows = provider.fetch(
        InterestProfile(
            priority_topics=["business"],
            avoid_topics=["technology", "world", "travel", "startups"],
        ),
        now=NOW,
    )

    assert len(rows) == 1
    assert rows[0].social_author == "@bloomberg.com"
    assert rows[0].follower_count == 490_000
    assert rows[0].topic == "business"


def test_bluesky_travel_survives_search_failure_and_uses_deeper_large_author_feed() -> None:
    observed_author_feed_urls: list[str] = []

    def fetch(url: str, _headers: dict[str, str] | None):
        if "searchPosts" in url:
            raise RuntimeError("public search unavailable")
        if "getProfiles" in url:
            return {"profiles": [{
                "did": "did:plc:nytimes",
                "handle": "nytimes.com",
                "followersCount": 1_340_000,
            }]}
        if "getAuthorFeed" in url:
            observed_author_feed_urls.append(url)
            return {"feed": [
                {"post": {
                    "uri": "at://did:plc:nytimes/post/disaster-1",
                    "author": {"did": "did:plc:nytimes", "handle": "nytimes.com"},
                    "record": {
                        "createdAt": "2026-08-28T17:30:00Z",
                        "text": "Rescue teams respond to flooding; several tourists are missing.",
                    },
                    "embed": {"external": {
                        "uri": "https://world.example.com/flooding",
                        "title": "Flooding halts rescues",
                        "description": "A world-news report about flooding, rescue teams, and missing tourists.",
                    }},
                    "likeCount": 900,
                    "replyCount": 100,
                    "repostCount": 300,
                    "quoteCount": 50,
                }},
                {"post": {
                    "uri": "at://did:plc:nytimes/post/travel-1",
                    "author": {"did": "did:plc:nytimes", "handle": "nytimes.com"},
                    "record": {
                        "createdAt": "2026-08-28T17:00:00Z",
                        "text": "A new travel guide for an overlooked destination.",
                    },
                    "embed": {"external": {
                        "uri": "https://travel.example.com/destination-guide",
                        "title": "A destination guide",
                        "description": "A source-backed travel guide with practical context about the destination and local tourism.",
                    }},
                    "likeCount": 30,
                    "replyCount": 4,
                    "repostCount": 10,
                    "quoteCount": 2,
                }},
            ]}
        raise AssertionError(url)

    rows = BlueskyTrendProvider(
        fetch_json=fetch,
        min_followers=10_000,
        min_engagement=10,
    ).fetch(
        InterestProfile(
            priority_topics=["travel"],
            avoid_topics=["technology", "business", "world", "startups"],
        ),
        now=NOW,
    )

    assert len(rows) == 1
    assert rows[0].topic == "travel"
    assert rows[0].follower_count == 1_340_000
    assert rows[0].url == "https://travel.example.com/destination-guide"
    assert observed_author_feed_urls and "limit=100" in observed_author_feed_urls[0]


def test_x_is_disabled_without_token_and_checks_live_user_metrics_with_token() -> None:
    calls: list[str] = []

    def fetch(url: str, headers: dict[str, str] | None):
        calls.append(url)
        assert headers == {"Authorization": "Bearer token"}
        return {
            "data": [{
                "id": "post-1",
                "author_id": "author-1",
                "text": "A travel industry update https://t.co/a",
                "created_at": "2026-08-28T17:00:00Z",
                "public_metrics": {"like_count": 20, "reply_count": 2, "retweet_count": 5, "quote_count": 1},
                "entities": {"urls": [{"expanded_url": "https://travel.example.com/update"}]},
            }],
            "includes": {"users": [{
                "id": "author-1",
                "username": "BigTravel",
                "public_metrics": {"followers_count": 1_200_000},
            }]},
        }

    disabled = XTrendProvider(
        fetch_json=fetch,
        bearer_token="",
        min_followers=10_000,
        min_engagement=10,
        fetch_metadata=lambda _url: ("Travel update", "A source-backed travel industry update with enough detail for the morning brief."),
    )
    assert disabled.fetch(InterestProfile(priority_topics=["travel"]), now=NOW) == []
    assert calls == []

    enabled = XTrendProvider(
        fetch_json=fetch,
        bearer_token="token",
        min_followers=10_000,
        min_engagement=10,
        fetch_metadata=lambda _url: ("Travel update", "A source-backed travel industry update with enough detail for the morning brief."),
    )
    rows = enabled.fetch(InterestProfile(priority_topics=["travel"]), now=NOW)
    assert rows and all(row.follower_count == 1_200_000 for row in rows)
    assert all(row.source_kind == "social" and row.social_platform == "X" for row in rows)


def test_x_following_timeline_uses_user_token_and_keeps_only_large_source_backed_accounts() -> None:
    calls: list[str] = []

    def fetch(url: str, headers: dict[str, str] | None):
        calls.append(url)
        assert headers == {"Authorization": "Bearer user-token"}
        return {
            "data": [
                {
                    "id": "large-post",
                    "author_id": "large-author",
                    "text": "Airlines publish a new travel policy https://t.co/large",
                    "created_at": "2026-08-28T17:00:00Z",
                    "public_metrics": {"like_count": 40, "reply_count": 4, "retweet_count": 8, "quote_count": 2},
                    "entities": {"urls": [{"unwound_url": "https://travel.example.com/policy"}]},
                },
                {
                    "id": "small-post",
                    "author_id": "small-author",
                    "text": "A popular-looking post https://t.co/small",
                    "created_at": "2026-08-28T17:10:00Z",
                    "public_metrics": {"like_count": 900, "reply_count": 40, "retweet_count": 100, "quote_count": 10},
                    "entities": {"urls": [{"unwound_url": "https://travel.example.com/small"}]},
                },
            ],
            "includes": {"users": [
                {"id": "large-author", "username": "TravelExpert", "public_metrics": {"followers_count": 250_000}},
                {"id": "small-author", "username": "TinyAccount", "public_metrics": {"followers_count": 9_999}},
            ]},
        }

    rows = XFollowingTimelineProvider(
        fetch_json=fetch,
        access_token="user-token",
        user_id="owner-123",
        min_followers=10_000,
        min_engagement=10,
        fetch_metadata=lambda _url: (
            "Airline travel policy",
            "A source-backed travel article with enough factual detail for the morning briefing.",
        ),
    ).fetch(
        InterestProfile(priority_topics=["travel"]),
        now=NOW,
    )

    assert len(calls) == 1
    assert "/users/owner-123/timelines/reverse_chronological" in calls[0]
    assert len(rows) == 1
    assert rows[0].social_author == "@TravelExpert"
    assert rows[0].follower_count == 250_000
    assert rows[0].topic == "travel"
    assert "已关注" in rows[0].source


def test_x_following_timeline_keeps_external_discovery_when_publisher_blocks_metadata() -> None:
    def fetch(_url: str, _headers: dict[str, str] | None):
        return {
            "data": [{
                "id": "finance-post",
                "author_id": "finance-author",
                "text": "Markets are repricing the new central-bank policy after the chair's speech.",
                "created_at": "2026-08-28T17:00:00Z",
                "public_metrics": {
                    "like_count": 120,
                    "reply_count": 20,
                    "retweet_count": 40,
                    "quote_count": 10,
                },
                "entities": {"urls": [{"unwound_url": "https://finance.example.com/policy"}]},
            }],
            "includes": {"users": [{
                "id": "finance-author",
                "username": "FinanceExpert",
                "public_metrics": {"followers_count": 2_000_000},
            }]},
        }

    rows = XFollowingTimelineProvider(
        fetch_json=fetch,
        access_token="user-token",
        user_id="owner-123",
        min_followers=10_000,
        min_engagement=10,
        fetch_metadata=lambda _url: (_ for _ in ()).throw(RuntimeError("publisher blocked")),
    ).fetch(InterestProfile(priority_topics=["business"]), now=NOW)

    assert len(rows) == 1
    assert rows[0].url == "https://finance.example.com/policy"
    assert rows[0].summary.startswith("Markets are repricing")
    assert rows[0].source_kind == "social"


def test_x_following_topic_classifier_does_not_treat_spain_as_ai() -> None:
    assert XFollowingTimelineProvider._topic_for(
        "Spain asks the EU for help processing migrants in Ceuta.",
        ["technology", "business", "travel"],
    ) == ""


def test_source_status_does_not_claim_reliable_travel_social_coverage_without_x() -> None:
    disconnected = SocialTrendNewsProvider(
        enabled=True,
        x_bearer_token="",
        x_oauth_status={
            "configured": True,
            "connected": False,
            "health": "DISCONNECTED",
            "requires_authorization": True,
            "requires_credits": False,
        },
    ).source_status
    assert disconnected["x"]["optional"] is True
    assert disconnected["topic_coverage"]["travel"]["status"] == "DEGRADED"
    assert disconnected["topic_coverage"]["travel"]["requires_x_for_reliable_social_coverage"] is True

    connected = SocialTrendNewsProvider(enabled=True, x_bearer_token="token").source_status
    assert connected["topic_coverage"]["travel"]["status"] == "CONNECTED"
    assert connected["topic_coverage"]["travel"]["requires_x_for_reliable_social_coverage"] is False


def test_hacker_news_uses_community_score_floor_instead_of_fake_follower_count() -> None:
    def fetch(url: str, _headers: dict[str, str] | None):
        if url.endswith("topstories.json"):
            return [1, 2]
        if url.endswith("/1.json"):
            return {"id": 1, "type": "story", "title": "AI systems", "url": "https://example.com/ai", "score": 99, "descendants": 100, "time": int(NOW.timestamp())}
        if url.endswith("/2.json"):
            return {"id": 2, "type": "story", "title": "Startup funding", "url": "https://example.com/startup", "score": 240, "descendants": 80, "time": int(NOW.timestamp()), "by": "founder"}
        raise AssertionError(url)

    rows = HackerNewsTrendProvider(
        fetch_json=fetch,
        min_score=100,
        fetch_metadata=lambda _url: ("Startup funding", "A source-backed article description with enough detail for narration."),
    ).fetch(
        InterestProfile(priority_topics=["startups"]),
        now=NOW,
    )
    assert len(rows) == 1
    assert rows[0].source_kind == "community"
    assert rows[0].follower_count is None
    assert rows[0].engagement_count == 320


def test_final_ranking_keeps_a_publisher_anchor_and_at_most_two_social_items() -> None:
    publisher = NewsItem(
        title="Publisher",
        source="Publisher",
        url="https://publisher.example/story",
        topic="business",
        relevance=0.9,
        importance=0.9,
        freshness=0.9,
        novelty=0.9,
        source_quality=0.95,
    )
    social = [
        NewsItem(
            title=f"Social {index}",
            source=f"Social {index}",
            url=f"https://social-source.example/{index}",
            topic="business",
            relevance=0.95,
            importance=0.95,
            freshness=0.95,
            novelty=0.95,
            source_quality=0.9,
            source_kind="social",
            follower_count=1_000_000 + index,
            engagement_count=10_000 + index,
            social_heat=0.99,
        )
        for index in range(3)
    ]
    ranked = rank_news([*social, publisher], profile=InterestProfile(priority_topics=["business"]), limit=3)
    assert len(ranked) == 3
    assert sum(item.source_kind != "publisher" for item in ranked) == 2
    assert any(item.source_kind == "publisher" for item in ranked)


def test_final_ranking_prefers_distinct_topics_before_repeating_a_hot_field() -> None:
    items = [
        NewsItem(
            title=f"Technology {index}",
            source="Hacker News",
            url=f"https://example.com/tech-{index}",
            topic="technology",
            relevance=0.95,
            importance=0.95,
            freshness=0.95,
            novelty=0.95,
            source_quality=0.85,
            source_kind="community",
            social_heat=0.99 - index * 0.01,
        )
        for index in range(2)
    ] + [
        NewsItem(title="Business", source="BBC", url="https://example.com/business", topic="business", relevance=0.8, importance=0.8, freshness=0.8, novelty=0.8, source_quality=0.9),
        NewsItem(title="World", source="BBC", url="https://example.com/world", topic="world", relevance=0.8, importance=0.8, freshness=0.8, novelty=0.8, source_quality=0.9),
    ]
    ranked = rank_news(items, profile=InterestProfile(), limit=3)
    assert {item.topic for item in ranked} == {"technology", "business", "world"}
