# Open-source boundary

This package is the website-only Morning Brief. Hardware BOX-3 firmware and the device Realtime bridge are not included.

## Main entry points

- Website app: `source/src/App.tsx`, `source/server/main.py`
- Homepage API setup: `source/src/components/life/SetupPanel.tsx`, `source/server/setup_routes.py`
- Publisher/social retrieval: `source/neuralpal/proactive/providers.py`, `social_news.py`
- X user authorization (optional): `source/neuralpal/proactive/x_oauth.py`, `source/server/x_routes.py`
- Editorial/grounding: `source/neuralpal/proactive/podcast.py`
- Website brief persistence: `source/server/web_brief.py`
- Realtime prompt/session: `source/server/realtime_prompt.py`, `realtime_service.py`
- Web experience: `source/src/components/life/NewsPodcastPlayer.tsx`, `ProactiveDailyPanel.tsx`

## Intentionally excluded

- `.env`, provider secrets, OAuth tokens, databases, user profiles, feedback history, cached audio, and the local wake sound
- BOX-3 firmware, device bridge, Wi-Fi credentials, and compiled images
- Full Shenzhou chat, calendar, memory palace, and agent desktop features
