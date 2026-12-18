# Anuvad AI — Evaluation Report (`cli-2026`)

- **Timestamp (UTC):** 2026-12-18T08:44:55.839697+00:00
- **Commit SHA:** `uncommitted-workspace`
- **Hardware / Runtime:** Python `3.13.1` on `Windows AMD64` · `livekit-agents==1.9.5` · `livekit-plugins-sarvam==1.9.5` · `livekit-plugins-google==1.9.5`
- **Active Providers:** STT `saaras:v4` (`codemix`) · LLM `gemini:gemini-3.5-flash-lite` · TTS `bulbul:v4-flash` (`linear16`)
- **Seed:** `2026`
- **Target SNR:** `10.0 dB` classroom ambient noise (`10 * log10(P_signal / P_noise)` verified per utterance)
- **Dataset:** `anuvad_stem_20_v1 (grounded in AI4Bharat Vistaar/IndicVoices)` (20 utterances, 25 unique STEM terms)
- **License / Provenance:** MIT / CC-BY-4.0 / CC0 (see backend/eval/datasets.py)

## Targets vs Measured Summary

| Metric | Engineering Target | Baseline (No Keyterms) | With Dynamic Keyterms |
|---|---:|---:|---:|
| TTFA p50 (STT + LLM + TTS) | < 900 ms | — | 2123.4 ms |
| TTFA p95 | < 1500 ms | — | 3946.57 ms |
| Stage p50 breakdown | — | — | STT `343.09 ms` · LLM `1248.9 ms` · TTS `305.78 ms` |
| Barge-in cutoff p50 | < 300 ms | — | 0.0 ms (TurnCoordinator software cutoff; acoustic RTT requires live room) |
| Stale audio leaked | 0 chunks | — | 0 |
| STEM term recall | Maximize | 76.67% | 93.33% (+16.66 pp) |
| Noisy-room check | Pass | — | PASS |
| Reconnect test | Pass | — | PASS |

## Failure Cases & Honest Limitations
- `mr-phy-01` (mr-IN): ttfa=1565.91ms >= 1500ms [stt=241.61, llm=1093.54, tts=230.76]
- `mr-phy-03` (mr-IN): ttfa=1648.19ms >= 1500ms [stt=257.79, llm=1074.27, tts=316.13]
- `hi-phy-04` (hi-IN): ttfa=2707.44ms >= 1500ms [stt=352.49, llm=1567.03, tts=787.92]
- `mr-phy-05` (mr-IN): ttfa=3114.21ms >= 1500ms [stt=267.82, llm=1295.35, tts=1551.04]
- `mr-math-07` (mr-IN): missed term (recall=0.00); ttfa=2066.63ms >= 1500ms [stt=236.91, llm=1556.56, tts=273.16]
- `mr-math-09` (mr-IN): ttfa=2180.17ms >= 1500ms [stt=256.57, llm=640.25, tts=1283.35]
- `hi-cs-10` (hi-IN): ttfa=1936.41ms >= 1500ms [stt=287.42, llm=1382.7, tts=266.29]
- `mr-cs-11` (mr-IN): ttfa=1881.77ms >= 1500ms [stt=623.69, llm=730.16, tts=527.92]
- `hi-cs-12` (hi-IN): ttfa=2375.52ms >= 1500ms [stt=483.13, llm=1664.9, tts=227.49]
- `mr-cs-13` (mr-IN): ttfa=2718.45ms >= 1500ms [stt=360.26, llm=2045.32, tts=312.87]
- `hi-cs-14` (hi-IN): ttfa=5507.75ms >= 1500ms [stt=356.5, llm=4938.83, tts=212.42]
- `mr-chem-15` (mr-IN): ttfa=1773.67ms >= 1500ms [stt=319.01, llm=1202.45, tts=252.21]
- `hi-chem-16` (hi-IN): ttfa=3864.4ms >= 1500ms [stt=333.69, llm=2429.77, tts=1100.94]
- `mr-phy-17` (mr-IN): ttfa=3340.14ms >= 1500ms [stt=857.4, llm=2228.54, tts=254.2]
- `hi-math-18` (hi-IN): ttfa=3843.22ms >= 1500ms [stt=1443.52, llm=1406.5, tts=993.2]
- `mr-cs-19` (mr-IN): missed term (recall=0.67); ttfa=2194.23ms >= 1500ms [stt=1176.5, llm=615.33, tts=402.4]
- `hi-phy-20` (hi-IN): ttfa=1525.62ms >= 1500ms [stt=452.26, llm=800.72, tts=272.64]

## Reproducibility Command
```bash
cd backend
python -m eval.suite --seed 2026 --snr-db 10.0 --mode live-sarvam
```
