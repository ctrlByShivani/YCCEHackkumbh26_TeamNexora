# Anuvad AI — Evaluation Report (`cli-2026`)

- **Timestamp (UTC):** 2026-12-18T14:49:41.930007+00:00
- **Commit SHA:** `0fcecf1`
- **Hardware / Runtime:** Python `3.13.1` on `Windows AMD64` · `livekit-agents==1.9.5` · `livekit-plugins-sarvam==1.9.5` · `livekit-plugins-google==1.9.5`
- **Audio Frontend & VAD:** Noise Cancellation `deepfilternet` + `Silero VAD` (`livekit-plugins-silero`)
- **Active Providers:** STT `saaras:v4` (`codemix`) · LLM `gemini:gemini-3.5-flash-lite` · TTS `bulbul:v4-flash` (`linear16`)
- **Seed:** `2026`
- **Target SNR:** `10.0 dB` classroom ambient noise (`10 * log10(P_signal / P_noise)` verified per utterance)
- **Dataset:** `anuvad_stem_20_v1 (grounded in AI4Bharat Vistaar/IndicVoices)` (20 utterances, 25 unique STEM terms)
- **License / Provenance:** MIT / CC-BY-4.0 / CC0 (see backend/eval/datasets.py)

## Targets vs Measured Summary

| Metric | Engineering Target | Baseline (No Keyterms) | With Dynamic Keyterms |
|---|---:|---:|---:|
| TTFA p50 (STT + LLM + TTS) | < 900 ms | — | 2043.52 ms |
| TTFA p95 | < 1500 ms | — | 5157.31 ms |
| Stage p50 breakdown | — | — | STT `335.14 ms` · LLM `1116.58 ms` · TTS `250.39 ms` |
| DeepFilterNet3 noise floor attenuation | Maximize | — | 28.28 dB (`406.54 ms/clip`) |
| Silero VAD boundary detection | 100% | — | 100.0% |
| Barge-in cutoff p50 | < 300 ms | — | 0.0 ms (TurnCoordinator software cutoff; acoustic RTT requires live room) |
| Stale audio leaked | 0 chunks | — | 0 |
| STEM term recall | Maximize | 88.33% | 100.0% (+11.67 pp) |
| Noisy-room check | Pass | — | PASS |
| Reconnect test | Pass | — | PASS |

## Failure Cases & Honest Limitations
- `mr-phy-01` (mr-IN): ttfa=1769.32ms >= 1500ms [stt=984.38, llm=588.29, tts=196.65]
- `hi-phy-02` (hi-IN): ttfa=2331.29ms >= 1500ms [stt=883.13, llm=927.86, tts=520.3]
- `mr-phy-03` (mr-IN): ttfa=3344.08ms >= 1500ms [stt=507.62, llm=2625.1, tts=211.36]
- `hi-phy-04` (hi-IN): ttfa=2807.46ms >= 1500ms [stt=497.5, llm=1476.81, tts=833.15]
- `hi-phy-06` (hi-IN): ttfa=1721.64ms >= 1500ms [stt=307.32, llm=884.41, tts=529.91]
- `mr-math-07` (mr-IN): ttfa=6805.26ms >= 1500ms [stt=156.58, llm=6418.07, tts=230.61]
- `mr-math-09` (mr-IN): ttfa=1516.23ms >= 1500ms [stt=242.18, llm=922.94, tts=351.11]
- `hi-cs-10` (hi-IN): ttfa=1749.66ms >= 1500ms [stt=137.54, llm=1424.65, tts=187.47]
- `mr-cs-11` (mr-IN): ttfa=4751.0ms >= 1500ms [stt=384.98, llm=4158.14, tts=207.88]
- `hi-cs-12` (hi-IN): ttfa=1711.64ms >= 1500ms [stt=463.93, llm=1020.97, tts=226.74]
- `mr-cs-13` (mr-IN): ttfa=3393.02ms >= 1500ms [stt=196.75, llm=2755.51, tts=440.76]
- `mr-chem-15` (mr-IN): ttfa=3560.88ms >= 1500ms [stt=175.24, llm=3115.47, tts=270.17]
- `hi-chem-16` (hi-IN): ttfa=1928.3ms >= 1500ms [stt=581.6, llm=1173.08, tts=173.62]
- `mr-phy-17` (mr-IN): ttfa=3073.83ms >= 1500ms [stt=596.52, llm=2158.12, tts=319.19]
- `hi-math-18` (hi-IN): ttfa=1940.9ms >= 1500ms [stt=182.83, llm=925.1, tts=832.97]
- `mr-cs-19` (mr-IN): ttfa=5070.58ms >= 1500ms [stt=362.96, llm=4379.54, tts=328.08]
- `hi-phy-20` (hi-IN): ttfa=2146.13ms >= 1500ms [stt=866.11, llm=1004.02, tts=276.0]

## Reproducibility Command
```bash
cd backend
python -m eval.suite --seed 2026 --snr-db 10.0 --mode live-sarvam --noise-cancellation deepfilternet
```
