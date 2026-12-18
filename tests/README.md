# Tutor AI — Test Suite Overview

## Automated Tests

- **Backend (`backend/src/__tests__/`)** — run via `npm test --prefix backend`:
  - `calculator.test.ts` — Math.js arithmetic, percentages, physics variables, unit conversions, algebraic simplification, symbolic derivatives, and injection blocking.
  - `knowledgeRetrieval.test.ts` — Verified curriculum passage matching, unknown-query grounding guard (`grounded: false`), and prompt-injection sanitization.
  - `conversationService.test.ts` — Interrupted-response played-text preservation, history compaction, reset, incremental `SentenceChunker`, and 16 kHz WAV encoding.
  - `quotaAndRouter.test.ts` — Free-tier policy enforcement (blocking paid models), rate-limit/quota/auth error classification, automatic Gemini-to-Groq fallback, double-exhaustion handling, and Groq rate-limit header parsing.
  - `serverAndWs.test.ts` — Live Express + WebSocket integration on an ephemeral port (`/health`, `/api/tools/*`, origin enforcement, concurrent session limit, ping/pong RTT echo, binary audio framing, `interrupt_ack`, and `reset_conversation`).

- **Frontend (`frontend/src/__tests__/`)** — run via `npm test --prefix frontend`:
  - `interruptionAndPlayback.test.ts` — Sub-50 ms local cancellation, `speechSynthesis.cancel()`, stale chunk rejection, and 10 rapid interruption cycles.
  - `endpointDetector.test.ts` — Natural filler/thinking pause preservation (`"umm..."`), fast complete-question endpointing, and explicit state machine transition enforcement.
  - `audioDspAndVoiceLock.test.ts` — Float32 <-> Int16 PCM conversion, resampling, RMS, 80-bin CMVN log-Fbank feature extraction, cosine similarity, and Marathi missing-voice safety.
  - `appRender.test.tsx` — React DOM render verification of controls, transcript, settings modal, and developer diagnostics panel.

## Manual Live-Audio & Credentialed Acceptance Checklist (Tests 1–12)

Once `GEMINI_API_KEY` and `GROQ_API_KEY` are added to `.env`, run `start.bat` and verify:
1. Basic English spoken Q&A ("What is photosynthesis?") — verify voice quality and `/health` active status.
2. Mid-response interruption ("Wait, explain it in Hindi.") — check Diagnostics panel `Interruption` p50/p95 (< 500 ms target) and zero stale audio.
3. Natural thinking pause ("Explain Newton's second law... umm... with a real-life example.") — confirm no premature interruption.
4. Background noise (fan, typing, ambient speech) — monitor `Noise Floor`, `Gate`, and `Silero VAD Prob`.
5. Laptop speaker echo test — confirm tutor voice does not self-interrupt.
6. Voice Lock enrollment (6 s) + non-enrolled speaker test — check `Voice Lock` similarity score & rejection recovery.
7. Provider fallback — switch routing or trigger Gemini limit -> verify Groq STT + `openai/gpt-oss-120b` + Kokoro/SpeechSynthesis preserves context.
8. Rapid interruptions (5+ consecutive) — confirm bounded buffer and zero duplicate responses.
9. Educational accuracy — Math, Physics, Chemistry, CS, GK, English grammar + calculator/retrieval badges.
10. Multilingual conversation — English, Hindi, Marathi, Hinglish.
11. 20+ minute continuous stability check — verify `sessionResumption` / `contextWindowCompression` and stable RAM/CPU.
12. Free-tier exhaustion — verify clean `RATE_LIMITED` banner with zero paid API substitution.
