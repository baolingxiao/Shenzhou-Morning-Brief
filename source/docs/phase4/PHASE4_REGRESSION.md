# Phase 4 Anti-Regression Report

Status: PASS.

- Full backend: 343 passed, 5 dependency/deprecation warnings.
- Frontend: 12 files / 37 tests passed; production build PASS; lint 0 errors.
- Post-podcast feedback: separate daily survey, required first-turn function receipt, speech-to-chip synchronization, repeated voice updates, and 13 topic routes all PASS.

- Phase 1 reliability tests are included in the full backend PASS; fake completion, response/memory mismatch, MOVE/CANCEL, confirmation, health, and receipts remain protected.
- Phase 2 golden intents: 100/100; conversation sequences: 100/100; false task creation 0; wrong mutation 0.
- Phase 3 hidden randomized evaluation: 280/280 across capacity, fixed events, infeasibility, metamorphic labels/order, recovery, relative constraints, and stop rule.
- Phase 3 seven-day simulation: PASS; deadline/fixed/wrong mutations 0, energy and stop accuracy 100%.
- Real Google E2E: PASS on Dai Jinxin account in non-primary `Shenzhou UAT`; CREATE/READ/MOVE/UPDATE/CONFLICT/CANCEL/DELETE; remaining remote test events 0.
- Morning podcast: Doubao Pro source-bounded narration + OpenAI Realtime WebRTC playback; live 10,000-follower social floor, Hacker News score floor, two-social/one-publisher mix, unsupported-number rejection, list-like-opening rejection, investment-advice rejection, stale-rules invalidation, queued-start, microphone interruption, response cancellation, unplayed-audio truncation, source-context follow-up, post-playback survey, idempotent feedback receipts, failed-save truthfulness, and next-day topic priority regressions PASS.
- BOX-3 bridge: 9 protocol tests PASS, including `morning_brief.play` through Realtime feedback tool execution and receipt acknowledgement. ESP-IDF compilation PASS; physical-device playback remains unverified because no serial BOX-3 was connected.
- Time reliability: same-day chat planning and manual Morning Brief routes now expose an injectable clock. Night-time test execution no longer changes the test outcome, while production still uses the real local time.

The migration was applied locally from `20260827_0005` to `20260827_0006` before real E2E. Tests never used the configured primary calendar; the E2E command overrode the target and enforced `[UAT]` prefix protection.
