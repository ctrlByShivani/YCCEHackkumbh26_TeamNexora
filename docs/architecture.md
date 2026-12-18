# Tutor AI — System Architecture

## 1. End-to-End Duplex Signal Flow

```text
Student Microphone (48 kHz mono, browser AEC enabled)
  |
  v
RNNoise WASM AudioWorklet (480-sample / 10 ms denoising frames)
  |
  v
CaptureAndGateProcessor AudioWorklet (/worklets/capture-processor.js)
  - Rolling RMS & adaptive noise floor estimation
  - Hysteresis noise gate + attack/release smoothing
  - Soft-clipping limiter + anti-aliased 48 kHz -> 16 kHz resampling
  - Zero-copy Transferable 512-sample (32 ms) Float32 frames
  |
  v
Silero VAD v5 ONNX Web Worker (frontend/src/workers/vad.worker.ts)
  - 300 ms pre-roll ring buffer + hysteresis onset/offset
  |
  +---> [If Tutor Speaking]: InterruptionEngine (< 50 ms local cancel)
  |        -> Stops AudioPlayback AudioBufferSourceNodes
  |        -> Cancels Kokoro worker & speechSynthesis.cancel()
  |        -> Bumps generationId & invalidates active responseId
  |        -> Sends control { type: "interrupt" } + streams student pre-roll
  |
  +---> [Optional Voice Lock]: voiceLock.worker.ts (ECAPA-TDNN ONNX)
  |        -> Computes 80-bin CMVN log-Fbank + 192-dim embedding after ~1.25s
  |        -> Cosine similarity check; rejects unrelated speaker gracefully
  |
  +---> AdaptiveEndpointDetector (300ms / 500ms / 900ms / 1500ms)
           -> Emits { type: "audio_stream_end" } at natural utterance end
  |
  v
Binary WebSocket Transport (/ws/tutor, 5-byte client header + 16 kHz PCM16LE)
  |
  v
Backend SessionManager + ProviderRouter
  |
  +---> Primary: GeminiLiveProvider (@google/genai v1beta BidiGenerateContent)
  |        - Native 16 kHz PCM in / 24 kHz PCM out
  |        - Hybrid VAD (automaticActivityDetection + client audioStreamEnd)
  |        - Input/output transcription, SlidingWindow compression, sessionResumption
  |        - Tool calls: calculate_math (Math.js) & retrieve_knowledge (KB)
  |
  +---> Fallback: GroqProvider (groq-sdk)
           - Utterance WAV -> whisper-large-v3-turbo STT
           - Streaming openai/gpt-oss-120b (fallback openai/gpt-oss-20b) + tools
           - Incremental SentenceChunker -> tts_chunk events
           - Browser Kokoro 82M ONNX (EN) / SpeechSynthesis (HI/MR/Hinglish)
  |
  v
Binary WebSocket Server Audio (10+N byte header + PCM16LE) -> AudioPlaybackManager -> Speaker
```

## 2. Binary WebSocket Framing

To eliminate unnecessary Base64 overhead on the browser <-> backend WebSocket leg:

- **Client -> Server Audio Frame (`0x01`)**:
  `[1B kind=0x01][4B uint32LE generationId][PCM16LE 16 kHz payload]`
- **Server -> Client Audio Frame (`0x02`)**:
  `[1B kind=0x02][4B uint32LE generationId][4B uint32LE sampleRate][1B idLen][UTF-8 responseId][PCM16LE payload]`

Frames carrying an older `generationId` or a cancelled `responseId` are dropped immediately in O(1) at both the backend and frontend.

## 3. Application State Machine

`IDLE -> CONNECTING -> LISTENING -> PROCESSING -> SPEAKING -> INTERRUPTED -> LISTENING`
Additional explicit states: `RECONNECTING`, `SWITCHING_PROVIDER`, `MUTED`, `RATE_LIMITED`, `ERROR`, `DISCONNECTED`.

## 4. Clocks & Latency Measurement Discipline

- Client-side timings (Network RTT via ping/pong echo, local interruption cancellation, EOU-to-first-playable-audio) use browser `performance.now()`.
- Server-side timings (Groq STT latency, LLM time-to-first-token) use Node.js `performance.now()`.
- Client and server timestamps are never subtracted directly from one another.
