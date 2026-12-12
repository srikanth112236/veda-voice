# Public Demo (`/demo`) — Playwright Audit

Date: 2026-12-12 · Stack: local API (`127.0.0.1:8001`) + local dashboard (`localhost:3000`)
+ local agent worker (`receptionist`, LiveKit Cloud project `steyzi-xvk89l73`)
+ Playwright Chromium (1042×654 viewport). Business under test: `vedasynk.com`.

## Baseline measurements (before fixes)

| Check | Result |
|---|---|
| Transcript panel | top 534, bottom 854 in a 654px viewport — **bottom ~200px below the fold** |
| Mute / End demo buttons | top 870 — **completely off-screen** |
| Page scroll after join | `scrollY = 147` — transcript autoscroll moved the whole page (`scrollIntoView`) |
| Agent audio element | `paused=false, muted=false, volume=1, currentTime advancing, readyState=4` (audible in automated Chrome) |
| Caller caption latency | YOU bubble **1.0s** after speech ended; nothing shown *while* speaking (no interim captions) |
| English Q&A | exact transcript + grounded answer |
| Spanish Q&A | full sentence transcribed, full Spanish answer (this run); earlier run fragmented to "Hola." |
| Mic test | permission label only — no level, no playback proof |

## Issues found, root causes, fixes

### P0-1 Transcript and controls below the fold — FIXED
Site header + hero + step rail pushed the call card down; transcript (854) and controls
(870–914) sat below a 654px viewport. The user literally could not see the live transcript
or the End button without scrolling.
**Fix:** hero hidden during precheck/call/ended steps, stage scrolled to top on entry,
controls sticky at card bottom. After: transcript 347–603 and End button 602–646 — both
visible at 654px height, `scrollY = 0`.

### P0-2 Page jumps on every transcript turn — FIXED
`LiveTranscript` used `scrollIntoView`, scrolling the window (measured `scrollY=147`).
**Fix:** scroll only the transcript container (`scrollTop = scrollHeight`).

### P0-3 Agent voice can be silent with no recovery — FIXED
We never called `room.startAudio()` and never listened to
`RoomEvent.AudioPlaybackStatusChanged`. On browsers where autoplay unlock fails, the SDK
knows playback is blocked but the UI showed nothing (our `play()` catch alone is not
reliable: muted/silent playback can "succeed").
**Fix:** `startAudio()` after connect; SDK playback-status events drive the
"Tap to enable Veda's voice" banner; the button calls `startAudio()` + unmute + play
inside a real click gesture.

### P1-4 No proof the caller's mic is sending — FIXED
Pre-call test only proved permission. During the call there was no indication the mic
was live ("dual voice" complaint).
**Fix:** live mic-level meter in pre-call (analyser over the test stream, "voice
detected" result) and during the call (bar + "Your mic is live (not played back, to avoid
echo)"). Measured 100% width while synthetic speech played. Local playback is
intentionally not routed back — that would echo through the agent.

### P1-5 No captions while the caller is speaking — PARTIALLY FIXED (residual)
Agent now publishes `transcript_interim` packets from `user_input_transcribed` and the
UI renders a provisional "hearing you…" bubble. In this run **no interim events arrived**
(Deepgram via LiveKit Inference emitted finals only; final caption latency was 1.0s).
The path is implemented end-to-end but provider-dependent — verify with Agent Insights
or a streaming-STT configuration before promising word-by-word captions.

### P1-6 Spanish sometimes fragmented to "Hola." — MITIGATED, residual risk
Root causes: demo STT was English-only (fixed earlier: multilingual STT + prompt
mirroring), English-accented TTS voice speaking Spanish, and utterance endpointing
splitting at pauses. Endpointing for demos widened (min 0.8s / max 4.5s). This run:
full Spanish sentence transcribed and answered fully in Spanish. Earlier runs still
fragmented occasionally, so treat Spanish as *usually* working, not guaranteed.
Recommended: explicit language setting (EN/ES/bilingual) forcing STT language, and a
Spanish-capable voice.

### P1-7 Polite phrases could end the demo early — FIXED
The agent's goodbye watchdog disconnected the room when the assistant said things like
"have a great day" — phrases the LLM uses mid-call. Demo mode now never auto-disconnects
on goodbye words; the 15-minute timeline, `end_call`, safety monitor and the user end it.

### P2-8 Silence prompts talk over the caller — MITIGATED
Demo mode no longer hangs up on silence, but at ~70s idle the "Are you still there?"
prompt fires right as a caller starts speaking. Suggestion: suppress prompts while VAD
reports speech (partially done via user-state check in `monitor_say`).

### P2-9 Endpointing/STT variance
Same English question transcribed perfectly twice and once dropped "plumbing".
Normal ASR variance; acceptable for a demo, note it in sales expectations.

### Open: agent session ended at 165s in an earlier local run
`duration_seconds=165, end_reason=agent_completed` while the browser stayed connected.
Child job logs are not captured locally. The frontend now detects agent departure
immediately (fixed earlier). Diagnose with LiveKit Agent Insights on a deployed run
before claiming a root cause.

## After-fix verification

- Transcript + controls visible without scrolling (rects above); `scrollY = 0`.
- Audio element playing (`currentTime` advancing, unmuted, volume 1); SDK playback
  status drives the enable-sound banner.
- Mic meter reaches 100% during speech; pre-call shows level + voice-detected result.
- English and Spanish questions transcribed and answered; countdown/phase live.
- `agent/tests`: 151 passed. Dashboard production build passes. mypy/ruff clean.

## Suggested upgrades (priority order)

1. Language selector on `/demo` (English / Spanish / Bilingual) forcing STT language
   per session + matching TTS voice with a Spanish voice ID.
2. Real-device mic/speaker QA pass (Chrome desktop, Safari iOS, Android) — automated
   browsers cannot prove audible output on hardware.
3. Verify interim captions with the production STT config; if unavailable, keep final
   captions and set expectations in the UI ("captions appear as Veda understands you").
4. Persist a checked-in Playwright spec (desktop + mobile viewports) in CI so layout
   regressions like P0-1 fail the build.
5. Agent Insights alerting on early agent-session closes (`agent_completed` < 60s).
