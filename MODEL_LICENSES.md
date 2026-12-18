# Model and Dependency Licenses — Anuvad AI (VoiceLock AI Upgrade)

All model artifacts, runtime code, and library dependencies included or pinned in this project were verified for open-source / compatible redistribution prior to integration.

## 1. Speech & Speaker Models

| Component | Artifact / Revision | Upstream Source | License | Commercial / Redistribution Notes |
|---|---|---|---|---|
| **Target Speaker Extraction** | `Scicom-intl/voice-isolator-cpu` (`agent-10m/int8`, rev `e5799ee4a33539658cc349a6d1b063694e382e87`) | [Hugging Face](https://huggingface.co/Scicom-intl/voice-isolator-cpu) | **Apache-2.0** | Causal 10M INT8 ONNX streaming model (`enroll.onnx` 3.48 MB, `step.onnx` 12.24 MB) + `voice_isolator_runtime.py`. Full license preserved at `backend/models/voice-isolator/LICENSE`. |
| **Voicebot Decoy Utterance** | `voicebot_decoy.npy` (4 s excerpt from LibriTTS-R `train-clean-100`) | [OpenSLR 141](https://www.openslr.org/141/) via Scicom repo | **CC BY 4.0** | Attribution notice preserved at `backend/models/voice-isolator/voice_isolator/resources/LICENSE.voicebot_decoy`. |
| **Speaker Verification Embedding** | `Wespeaker/wespeaker-ecapa-tdnn512-LM` (`voxceleb_ECAPA512_LM.onnx`, rev `a2f3dcb1c8702caccc7a55ceb57f5e8d1842112b`) | [Hugging Face](https://huggingface.co/Wespeaker/wespeaker-ecapa-tdnn512-LM) | **CC BY 4.0** | Official WeSpeaker ONNX export (192-d embedding). Attribution & model card preserved at `backend/models/ecapa/README.md`. |
| **Voice Activity Detection** | Silero VAD (bundled via `livekit-plugins-silero==1.9.5`) | [LiveKit Agents / Silero](https://github.com/snakers4/silero-vad) | **MIT** | Runs locally on CPU inside the persistent backend. |
| **Cloud Streaming Speech & LLM** | Sarvam `saaras:v4` (STT), `sarvam-105b` (LLM), `bulbul:v4-flash` (TTS) | Sarvam AI API (via `livekit-plugins-sarvam==1.9.5`) | Commercial API / Provider Terms | Accessed server-side only using private environment keys (`SARVAM_API_KEY` never packaged in APK). |

Pinned model SHA-256 checksums are recorded in `backend/models-manifest.json` and checked by `tools/fetch_voicelock_models.py`. License and attribution copies are distributed in `docs/licenses/`, even though cached model binaries are excluded from the source ZIP.

## 2. Backend Python Dependencies

Direct dependencies pinned in `backend/requirements.txt` (resolved lockfile in `backend/requirements-lock.txt`):

| Package | Version | License |
|---|---|---|
| `livekit-agents[sarvam,silero]` | 1.9.5 | Apache-2.0 |
| `fastapi` | 0.168.3 | MIT |
| `uvicorn` | 0.58.0 | BSD-3-Clause |
| `firebase-admin` | 7.8.0 | Apache-2.0 |
| `python-dotenv` | 1.2.4 | BSD-3-Clause |
| `onnxruntime` | 1.32.0 | MIT |
| `kaldi-native-fbank` | 1.24.0 | Apache-2.0 |
| `sympy` | 1.14.0 | BSD-3-Clause |
| `scipy` | 1.18.1 | BSD-3-Clause |
| `numpy` | 2.5.5 | BSD-3-Clause |
| `soundfile` | 0.14.0 | BSD-3-Clause |
| `httpx` | 0.28.1 | BSD-3-Clause |
| `psutil` | 7.2.2 | BSD-3-Clause |
| `pytest` | 9.2.0 | MIT |

## 3. Android Dependencies

Pinned in `android/gradle/libs.versions.toml` and `android/app/build.gradle.kts`:

| Library | Version | License |
|---|---|---|
| AndroidX Compose BOM, Material3, Activity, Lifecycle, Navigation, Room, DataStore, Credentials | Pinned in `build.gradle.kts` | Apache-2.0 |
| `io.livekit:livekit-android` (includes WebRTC Android audio stack) | 2.20.2 | Apache-2.0 (WebRTC BSD-3-Clause) |
| `com.squareup.okhttp3:okhttp` | 4.12.0 | Apache-2.0 |
| `org.jetbrains.kotlinx:kotlinx-serialization-json`, `kotlinx-coroutines-play-services` | 1.8.1 / 1.10.2 | Apache-2.0 |
| `com.google.firebase:firebase-auth`, `com.google.android.libraries.identity.googleid:googleid` | 23.2.0 / 1.1.1 | Apache-2.0 |

## 4. Educational Reference Sources (RAG)

`backend/rag.py` indexes concise, in-memory foundational formulas, SI units, definitions, and algorithmic complexity notes aligned with:
- OpenStax University Physics / Calculus / Chemistry (CC BY 4.0 core physical/mathematical definitions)
- NCERT Class 11–12 foundational curriculum concepts
- Standard algorithmic complexity references (CLRS / official language specifications)

Notes are original short curriculum summaries; no NCERT or CLRS textbook chapters are copied or indexed. Source links verified for selected entries are in `rag.SOURCE_URLS`; notes without a verified link are not displayed as sourced citations. Retrieval uses lexical terms and aliases, not a semantic embedding model. The Python documentation and CP-Algorithms links identify the supporting open references.
