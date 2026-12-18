# VaaniSTEM

### Sub-second Vernacular Voice STEM Engine · HackKumbh 2026

**Team Nexora** · **Problem statement: ED-02**

VaaniSTEM is a proposed real-time, multilingual AI voice tutor for Indian STEM students. It is designed to make it easier to ask questions, explore concepts, and learn in Hindi, Marathi, English, and code-mixed speech—using a natural, interruptible voice conversation.

> **Project status:** This repository is at its initial setup stage. The capabilities, architecture, and metrics described below are plans and targets, not implemented features or achieved results.

---

## The problem

Voice-based STEM learning needs to work the way students actually speak and learn. A useful tutor must handle:

- **Hinglish and regional-language speech:** Students naturally switch between Hindi, Marathi, and English, sometimes within a single sentence.
- **English STEM terminology:** A Hindi or Marathi explanation may include English terms such as *photosynthesis*, *acceleration*, or *quadratic equation*. These terms need to be recognized accurately and in context.
- **Classroom background noise:** Nearby conversations and other ambient sounds can make speech harder to understand.
- **Slow voice responses:** Long pauses between a question and the tutor’s first spoken response can make conversation feel unnatural.
- **No way to interrupt:** Students should be able to speak up, correct themselves, or ask a follow-up without waiting for the AI to finish speaking.

## Our solution

VaaniSTEM aims to provide **interactive, full-duplex, voice-based STEM education**. The planned experience streams microphone audio to speech recognition while the student speaks, generates an AI tutor response, and begins streaming speech playback without waiting for a complete response.

Voice activity detection (VAD) is intended to let the student interrupt playback mid-sentence. A visual companion is planned to display relevant formulas, code, or other supporting material alongside the conversation.

## Planned capabilities

All items below are **planned**; none are represented as implemented in this initial repository.

| Area | Planned capability |
|---|---|
| Audio input | Live microphone audio streaming |
| Languages | Hindi, Marathi, and English |
| Speech understanding | Code-mixed speech and English STEM terminology |
| Tutoring | AI-powered STEM explanations |
| Audio output | Streaming text-to-speech |
| Conversation control | Mid-sentence voice interruption (barge-in) |
| Recognition guidance | Dynamic injection of up to 50 STEM keyterms |
| Learning support | Formula and code visual companion |
| Observability | Live telemetry HUD |

## Proposed technology stack

These are proposed components, not dependencies or integrations already present in the repository.

| Layer | Proposed technology |
|---|---|
| Frontend | React / Next.js |
| Backend | Python / FastAPI |
| Real-time communication | WebSocket / WebRTC |
| Speech recognition | Sarvam AI streaming speech-to-text (STT) |
| AI tutor | Selected LLM API |
| Voice generation | Sarvam Bulbul streaming text-to-speech (TTS) |
| Voice activity detection | Silero VAD or an approved alternative |

## Proposed system architecture

The diagram shows the intended flow; it does not indicate that these components are currently connected.

```mermaid
flowchart LR
    M[Student microphone] -->|Live audio| STT[Streaming STT]
    STT -->|Recognized, code-mixed text| T[AI STEM tutor]
    T -->|Response text and learning context| TTS[Streaming TTS]
    TTS -->|Audio chunks| P[Student audio playback]
    T -->|Formula, code, or supporting material| V[Visual companion]

    M -.->|Audio activity| VAD[VAD monitors for student speech]
    VAD -.->|Barge-in detected: stop playback and cancel or revise response| P
    VAD -.->|Interrupt signal| T
```

## Performance targets

> **Targets only — these are goals for evaluation, not achieved measurements.**

| Metric | Target |
|---|---:|
| Time to first audio (TTFA), p50 | **< 900 ms** |
| Time to first audio (TTFA), p95 | **< 1,500 ms** |
| Barge-in playback cutoff | **< 300 ms** |
| Embedded English STEM-term recall | **Accurate recall of 25 terms** |

Measurements will need to be collected under documented test conditions before any target can be reported as achieved.

## Testing and evaluation plan

The planned evaluation will include:

1. **20-utterance code-mixed STEM stress suite:** Test Hindi, Marathi, and English utterances containing code-switching and embedded English STEM vocabulary. Track recognition quality, keyterm recall, response behavior, and latency.
2. **Classroom-noise evaluation at 10 dB SNR:** Test the audio pipeline with speech mixed with classroom-like background noise at a signal-to-noise ratio of 10 dB.
3. **Latency and interruption checks:** Measure TTFA percentiles and the time from detected student speech to playback cutoff.
4. **Visual companion checks:** Confirm that relevant formula or code content can accompany tutor explanations when available.

These are planned tests; no evaluation results are available yet.

## Development roadmap

- [ ] Set up the repository and agree on the application architecture.
- [ ] Integrate streaming speech recognition and evaluate multilingual, code-mixed input.
- [ ] Build the AI STEM tutor response flow.
- [ ] Add streaming speech generation.
- [ ] Implement VAD-driven barge-in and measure playback cutoff.
- [ ] Integrate the web experience, visual companion, and live telemetry HUD.
- [ ] Run the code-mixed stress suite and 10 dB SNR evaluation; report measured results against targets.
- [ ] Explore Android support as a future platform.

## Team

**Team Nexora** — HackKumbh 2026

## References

Official documentation for the proposed technologies:

- [Sarvam AI Developer Documentation](https://docs.sarvam.ai/) — speech, text, and language APIs.
- [React Documentation](https://react.dev/learn) — React concepts and application development.
- [FastAPI Documentation](https://fastapi.tiangolo.com/) — Python API framework.
- [WebRTC](https://webrtc.org/) — real-time communication for the web.
- [LiveKit Documentation](https://docs.livekit.io/) — real-time voice, video, and agent platform.

These links are references only; they do not imply that any of these technologies has been selected for implementation or integrated.

## Our vision

We envision a STEM tutor students can talk to naturally—in the languages and mix of languages they use every day. By combining responsive voice interaction with clear visual explanations, VaaniSTEM aims to make asking questions feel easy, immediate, and accessible.

**VaaniSTEM: learn STEM by speaking your language.**
