# Known Limitations & Engineering Notes

1. **Cloud API Key & Quota Dependencies**:
   - Real-time Gemini Live (`gemini-live-1`) and Groq (`whisper-large-v3-turbo`, `openai/gpt-oss-120b`, `openai/gpt-oss-20b`) responses require valid `GEMINI_API_KEY` and/or `GROQ_API_KEY` values in `.env`.
   - Free-tier quotas apply (e.g., Gemini Live `gemini-live-1` free tier: 5 RPM, 65,000 TPM, 20 RPD, 5 concurrent sessions; Groq free tier: 10 RPM, 100 RPD, 8K TPM on `gpt-oss-120b`/`gpt-oss-20b` and 1,800 ASH on `whisper-large-v3-turbo`).
2. **Groq Fallback Latency & TTS Coverage**:
   - Unlike Gemini Live's native speech-to-speech pipeline, the Groq fallback must upload each complete utterance WAV to Whisper, wait for transcription, stream LLM tokens, and synthesize speech locally.
   - `kokoro-js` (`Kokoro-82M-v1.0-ONNX`) provides local English (`en-us` / `en-gb`) voices (~80+ MB quantized download cached on first use). Hindi (`hi-IN`), Marathi (`mr-IN`), and Hinglish fallback TTS rely on OS/browser `speechSynthesis` voices. If the user's Windows/browser installation lacks a Marathi or Hindi voice pack, the app explicitly refuses to mispronounce Devanagari in an English voice and displays a clear text-only notice.
3. **Local Speech Recognition Warm-up**:
   - Ollama Local uses Whisper tiny in a browser worker. Its quantized model files must download once and be cached before offline use. Short, noisy, accented, or code-switched speech can still be mistranscribed; use the text input when precision matters.
4. **RNNoise Sample Rate Requirement**:
   - `@timephy/rnnoise-wasm` operates strictly on 48 kHz 480-sample frames. `AudioCaptureManager` requests `new AudioContext({ sampleRate: 48000 })`. If a user's audio hardware/driver forces a non-48 kHz `AudioContext`, RNNoise is safely bypassed while browser noise suppression and the adaptive noise gate remain active.
5. **Voice Lock Speaker Verification Trade-offs**:
   - `Wespeaker/wespeaker-voxceleb-ecapa-tdnn512` (~24.8 MB ONNX) requires downloading the model once from Hugging Face Hub on first activation (cached in browser CacheStorage afterward).
   - Two-stage verification intentionally lets local Silero VAD interrupt immediately (< 50 ms) and verifies the speaker embedding after ~1.25 seconds of speech. Very short background utterances (< 1.25 s) or extreme acoustic distortion may reduce verification confidence; speaker verification should not be treated as 100% foolproof security or perfect background-speaker rejection.
6. **Single-Process In-Memory Sessions**:
   - Session conversation history and quota state are stored in-memory on the Node.js backend (no database in v1). Restarting the backend resets active sessions.
