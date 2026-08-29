# News sources and trust policy

X（原推特）是**可选**资讯来源。不配置时，晨报仍使用出版社 RSS、Bluesky 和 Hacker News。

## High-audience discovery

- **X following timeline（可选）:** OAuth 2.0 read-only access to the user's own followed-account timeline. Configure Client ID / Secret on the homepage API setup page, then connect the account in Morning Brief wake settings. Create the app at https://developer.x.com/en/portal/dashboard. Every candidate must have at least 10,000 followers, meet the configured engagement floor, be recent, and link to an external article. X popularity is a discovery/ranking signal, not automatic factual authority.
- **Bluesky AppView:** keyless public search plus large publisher-owned feeds, followed by a live profile lookup. The same 10,000-follower floor and external-link rule apply.
- **Hacker News official API:** keyless community discovery. It uses score/comments rather than inventing a follower count.

If a publisher blocks metadata retrieval, a qualified X post may remain as an explicitly labelled social discovery record, but it still needs an external URL and is never relabelled as publisher-confirmed reporting.

## Publisher anchors

- Technology: BBC Technology; Ars Technica
- Business: BBC Business
- World: BBC World
- Politics: NPR Politics
- Health: BBC Health
- Travel: The New York Times Travel
- Food: The New York Times Dining & Wine
- Science: BBC Science & Environment
- Sports: BBC Sport
- Culture: BBC Entertainment & Arts
- Education: BBC Education
- Environment: The Guardian Environment
- Startups: TechCrunch Startups

A three-story brief contains at most two social/community discoveries and keeps one publisher anchor when one is available. Doubao is the Chinese editor, not a news source. OpenAI Realtime is the playback/conversation layer, not a news source.
