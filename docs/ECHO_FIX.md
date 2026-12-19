# Native self-echo and latency correction — 1.1.2

The handset user reported that 1.1.1 reacted to its own synthesized speech, and that 1.1.2 still felt slow. Earlier synthetic passes do not resolve these human regression reports.

## Existing application changes

- Select WebRTC software AEC instead of OEM hardware AEC, with communication routing and a single software noise-suppression stage. Playback travels through WebRTC's render path. No second adaptive AEC or aggressive denoiser is stacked on it.
- Inspect actual decoded tutor PCM and post-processing microphone PCM using track sinks. A bounded channel moves correlation work off audio callbacks. Windows remain in RAM, are cleared at disconnect and are never recorded for diagnostics.
- Use lagged normalized waveform correlation with hysteresis as echo evidence. This is neither speaker authentication nor a distance/confidence measurement. Automatic local interruptions are reversible mutes in every mode. Confirmed server interruption and manual stop advance the playback fence.
- Compare backend input against actual 20 ms outgoing TTS chunks. Strong matches become equal-duration silence before VAD/STT. Tests check PCM sample counts, input clock and output generation checks.
- VAD alone does not irreversibly cancel an open-conversation answer during playback or its recent tail. Provisional STT is checked against acoustic evidence and actual current/recent tutor text. Rejected echo utterances stay fenced across garbled late finals. Fresh strong target-speaker evidence can override uncertain text/correlation overlap, preserving genuine repetitions of STEM terms.
- Native diagnostics showed roughly 2–2.8 seconds from the first LLM token to the first TTS frame in several development runs. Complete Hindi/Marathi clauses now flush immediately. The installed Sarvam plugin ends its shared output emitter on the first flush completion, so the native engine reuses the backend's existing persistent `TTSPool`/`TTSSocket` with a bounded, cancellation-owned clause adapter (`native_tts.py`). A regression test verifies that audio after the first flush is retained.
- A 16-question authored development comparison measured LLM first-token p50/p95 of about 750/1786 ms for `sarvam-105b` and 657/1281 ms for `gemma4`. Both passed the same text/verified-board keys; this is a small dev check, not a held-out accuracy result. Default to Sarvam `gemma4`, with `sarvam-105b` fallback before any output if the primary stalls/fails. `ANUVAD_LLM_MODEL` can reverse the order. DNS/TLS prewarming uses the supported SDK method. Numerical answers still come directly from the deterministic verifier.

References: [LiveKit audio options](https://docs.livekit.io/reference/client-sdk-android/livekit-android-sdk/io.livekit.android/-audio-options/index.html), [Sarvam streaming/flush contract](https://docs.sarvam.ai/api-reference/text-to-speech/stream). Device-dependent AEC and cloud timing require real measurements; flags and development checks do not prove handset performance.

## Reproduction and limits

```powershell
backend\.venv\Scripts\python.exe -m pytest backend -q
backend\.venv\Scripts\python.exe backend\check_echo_loopback.py
backend\.venv\Scripts\python.exe backend\check_voicelock_live_room.py
backend\.venv\Scripts\python.exe backend\check_answer_models.py
$env:JAVA_HOME = 'C:\Program Files\Java\jdk-21'
android\gradlew.bat -p android :app:assembleDebug :app:testDebugUnitTest :app:lintDebug :app:assembleRelease
```

Current results: `deliverables/echo-loopback-check.json`, `voicelock-live-room-check.json`, `native-model-comparison.json`, `echo-fix-backend-tests.log`, `echo-fix-build.log`, `echo-fix-ui-tests.log` and `FINAL_VALIDATION.json`. The loopback test uses a continuous synthetic microphone clock, decoded RTC replay at 160 ms delay and synthesized student double-talk. Server control latency is separate from Android's provisional mute and physical audible cutoff.

Development failures exposed both directions: correlation-only gating missed codec-distorted echo, while over-filtering held genuine speech. These failures are not presented as achieved ED-02 targets. A regenerated enrollment fixture was rejected by the unchanged quality gate, and one provider fixture preparation timed out; neither was counted as a passed session.

Version 1.1.2 is installed on the existing Motorola handset with the same Firebase package/certificate. Updated backend retesting remains necessary. Wired/Bluetooth routes, quiet student overlap, held-out classrooms and physical sub-second/cutoff gates are not certified. No additional API key or paid service was added.
