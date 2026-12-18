# Architecture and contract

```mermaid
flowchart LR
  A[Native Compose Android] -->|Firebase ID token · HTTPS control| F[FastAPI · verified Google identity]
  F -->|short-lived room-scoped JWT| A
  A <-->|continuous Opus WebRTC · AEC| L[Unique LiveKit room]
  L <-->|streaming PCM| E[Python session engine]
  E --> V[Early Silero VAD]
  E <-->|persistent realtime STT · live hints| S[Saaras v4]
  E <-->|streamed tokens · bounded context| M[Sarvam 105B]
  E <-->|pooled streaming TTS| T[Bulbul v4 Flash]
  E -->|reliable typed data| L
```

FastAPI and each room engine run in one persistent process. LiveKit Agents 1.9.5 supplies supported Sarvam STTRealtime, LLM and pooled streaming TTS adapters, plus Silero VAD. This deliberately does not require a separate LiveKit AgentServer/dispatch worker: a server token joins `tutor-{session_id}` before returning the student token. Never run multiple Uvicorn workers without adding shared ownership/limits and a session worker mechanism.

## Control plane

| Method/path | Authorization | Behavior |
|---|---|---|
| GET `/health` | None | Process/version/config presence; `ready=false` when configuration is missing. No credit/region benchmark implied. |
| POST `/v1/sessions` | Real Firebase Google ID token | `{language,subject,topic}`; unique room, one active session per identity, server capacity limits and at most six create/eval attempts/minute. |
| POST `/v1/sessions/{id}/end` | Owner | Immediately closes engine/room. Idempotent for already-removed IDs; a different active owner's room returns 404. |
| POST `/v1/evaluations` | Verified identity | Validates consent/corpus/config, launches real benchmark job; at most one job per identity, two globally. |
| GET `/v1/evaluations/{run}` | Owner | Actual progress/results/failures, no fake progress timer. |
| GET `/v1/evaluations/{run}/report` | Owner | Markdown report from actual job data. |

Session response: `session_id`, `room_name`, `livekit_url`, `participant_token`, `expires_at` (Unix seconds). Tokens expire in fifteen minutes, grant only the unique room and microphone publishing, and carry no provider secret. The server closes sessions at fifteen minutes or earlier configured limit and removes rooms. Token expiry/reconnection beyond that bound requires ending and starting a new session. Google tokens are refreshed once after HTTP 401. Idempotent control requests have bounded jittered retries for server errors; session creation is not blindly replayed. SDK reconnect handles transient room interruptions.

Languages: `mr-IN`, `hi-IN`, `en-IN`. Subjects: Maths, Physics, Chemistry, Computer Science. Topic limit 200 characters. All releases require HTTPS/WSS. Debug HTTP hosts are explicitly enumerated.

## Reliable data contract

Topic `anuvad.events` carries server-to-client events from the verified room identity `tutor-{id}`. Topic `anuvad.control` is accepted only from `student-{id}`. The room token isolates participants. Packets are UTF-8 JSON, maximum 15,000 bytes:

```json
{"schema_version":1,"session_id":"actual-room-session","turn_id":4,"sequence":17,"type":"state","payload":{"state":"speaking","segment_id":"turn-4-speech"}}
```

Types: `state`, `transcript`, `visual`, `vad`, `interrupt`, `telemetry`, `keyterms`, `error`. Control types: `sync`, `interrupt`, `keyterms`, `mute`. Unknown events and malformed/oversized JSON are ignored; unknown schema versions are rejected. Sequence is strictly increasing per sender/session. The client rejects wrong session IDs, reordered packets and turns older than its cancellation fence. Transcript identity is `(turn,speaker,segment)`, so partials become finals instead of duplicating. Visual identity is `(turn,segment)` and updates replace previous content. Native smartboard kinds are formula, code, definition and diagram; generated HTML/code is never executed.

Initial connect and reconnect request `sync`; the server returns current state and configured hints at the current turn/sequence. It does not replay old audio or hallucinate missed captions. Previously rendered final captions remain local. The current implementation synchronizes at the spoken turn segment, not word-level TTS timing. Smartboard text comes from a separate cancellable model request based on the actual generated explanation.

## Cancellation and audio ownership

Silero speech-start immediately increments the engine turn fence, cancels old LLM/TTS tasks, clears the RTC audio source queue and emits an interrupt. Each outgoing frame and event checks its turn. Structured concurrency cancels the TTS consumer if token generation fails and vice versa. Context is capped at 24 items plus preserved system instructions. TTS's supported connection pool is prewarmed after session creation; audio is streamed while LLM generation remains incomplete. Queues are bounded and visual generation runs off the audio path.

Android also suppresses subscribed remote track volume on a local WebRTC speaking indication while receiving tutor audio. It leaves the microphone enabled, sends an interrupt and refuses to resume for the previous turn. The source is cleared server-side before a fresh speaking event opens local volume. This is a generation/data fence; in-flight RTP/jitter buffer behavior still needs acoustic validation. **Zero stale audible audio and <300 ms cutoff have not been demonstrated.** WebRTC's speaking indication is not an on-device Silero detector and can include signaling latency. Classroom echo/noise tuning is a required device gate.

The LiveKit AudioSwitch handler owns communication-mode audio focus and routing. The app releases room/tracks on End, background, focus loss and ViewModel clear, with no background voice service or wake lock. Room reconnect cannot silently create a second capture track. Available route selection includes devices exposed by the SDK; Bluetooth discovery also depends on OS permission/device support and is not hardware-validated. Device foreground/rotation/permission/phone-call tests remain separate from reducer tests.

## Measurement boundaries

Engine timings use Python `time.monotonic()` for STT end-event-to-final, LLM request-to-first-token, first-text-to-TTS-frame and speech-end-event-to-server-first-frame. None is acoustic TTFA. The classroom timer uses Android `SystemClock.elapsedRealtime()`. Nearest-rank percentiles return unknown for empty/invalid samples. Acoustic timestamps must share one capture clock per row and include provenance. Missing measurements remain unknown, failures remain explicit, and data packet rejection is not counted as stale audio.

The realtime plugin supports Saaras v4 `config.update` keyterms mid-call. The UI reports configured/queued hints; it does not claim a provider acknowledgement from the adapter's internal socket. Hint changes are never implemented as transcript autocorrection. Benchmark clean and noisy raw recognition separately from any later display formatting.
