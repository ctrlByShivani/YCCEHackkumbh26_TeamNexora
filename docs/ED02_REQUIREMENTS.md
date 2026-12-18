# ED-02 implementation and evidence

The supplied participant handbook pages 23–25 and global governance pages 3–6 were read as requirements evidence. The Android application remains the primary deliverable; a separate experiment cannot establish its latency or accuracy.

| Handbook requirement | Native application | Evidence / remaining gate |
|---|---|---|
| Live full-duplex microphone streaming | Kotlin/LiveKit WebRTC, continuous 20 ms backend PCM | Actual provider/RTC integration check; no record-upload-reply substitution |
| At least two Indian languages and English STEM terms | Marathi, Hindi, English; Saaras codemix | Synthetic code-mixed dev suite; human stage generalization pending |
| Early VAD and natural interruption | Silero plus two-stage target-conditioned/ECAPA gate; client mute and generation fence | Background rejection and genuine cancellation pass in a real RTC smoke; physical cutoff pending |
| Up to 50 dynamic keyterms | Topic/subject routing and provider updates, bounded term count/encoding | Unit tests and synthetic paired ablation; human corpus pending |
| p50 TTFA <900 ms, p95 <1500 ms | Stage timings exposed; unknown audible values stay unknown | NOT demonstrated for the native phone over 20 utterances |
| Cutoff <300 ms and zero stale audio | Immediate provisional mute; confirmed cancellation clears source, LLM/TTS and turn state | Actual physical cutoff/stale-audio gate NOT measured; identity confirmation can take 0.5–1.2 seconds |
| 20 utterances, 25 terms, 10 dB SNR | Reproducible dev scripts and licensed synthetic speech/noise | Synthetic results in BENCHMARK_RESULTS.md; not claimed as human classroom results |
| Synced minimal visual companion | Native formula/code/definition cards; syntax/numerical checks | Actual visual events received in streaming smoke; references use source links when verified |
| Telemetry HUD and report | Stage timing, VAD, language, transcripts, isolation diagnostics and exports | Measurements distinguish server proxies, decoded RTC audio and unmeasured physical audio |
| Unseen noisy-room questions | Generic provider inference, retrieval and deterministic calculations | No lookup table keyed to judge questions; live blind test still required |
| Reproducible source and freeze | Source ZIP, build/run scripts, pinned model hashes and dependency lock | Owner's public repo and submission freeze SHA pending |

The handbook permits managed APIs and pretrained models for ED-02; it does not require training an acoustic model. It also does not guarantee free provider usage. No change was made to the user's Google account or billing plan.
