# Cost and release status

Updated 18 December 2026. No additional API key is required for the configured Android voice pipeline. Existing Firebase, Sarvam and LiveKit credentials remain in local private files.

The local FastAPI server, VoiceLock extraction, ECAPA verification, Silero VAD, cached educational notes and SymPy run on the existing computer without a model API subscription. Android Studio/SDK and the existing phone are reused.

The current speech pipeline uses Sarvam cloud STT, LLM and TTS plus LiveKit Cloud transport. **It is not an unlimited free or offline application.** Sarvam offers initial credits followed by metered usage; a zero monthly commitment does not mean zero usage charges. LiveKit has a free Build allowance with usage limits. Check the account dashboards before a stage run. No billing plan was upgraded and no purchase was made.

Official pricing checked on 18 December 2026: [Sarvam API pricing](https://www.sarvam.ai/api-pricing), [LiveKit pricing](https://livekit.com/pricing).

Cost controls already applied: a local backend, on-CPU isolation/verification, cached retrieval, bounded session duration, concise responses, cancellation of obsolete generation, and direct deterministic speech for supported calculations (no answering-LLM call for those results). Model weights are cached rather than downloaded on every session. No new paid provider was introduced into the Android app.

A completely local speech stack would require replacing cloud STT/TTS/LLM and validating Marathi/Hindi accuracy and speed on this CPU. It has **not** been demonstrated to satisfy the sub-second targets. The separate `backend/ed02` experiments still use cloud speech; they are not proof of an offline or free native APK.

## Release gates

The APK is installable with the existing debug certificate and Firebase Google configuration. This preserves the working device sign-in. It is a tested engineering build, not a signed Play Store production release.

Still required before claiming production readiness or an ED-02 stage pass:

- Human speaker recordings and an independent held-out noisy-classroom evaluation; per-device speaker threshold calibration.
- Actual handset acoustic/loopback TTFA, cutoff and stale-audio measurements across 20 utterances, Bluetooth/wired routes and low-end hardware.
- Load/soak, battery/thermal tests and recovery under sustained venue network loss.
- Public deployment HTTPS hosting, production signing and OAuth certificate registration, privacy/guardian-consent review, and operational quota monitoring.
- Team details, a public source repository chosen by the owner, and a frozen source commit for the handbook submission. No GitHub upload was performed.

The user-facing VoiceLock consent is optional and explicit. Adult/guardian self-attestation is not a verified guardian identity or a legal-compliance certification. Enrollment quality checks can reject noise and inconsistent voices but cannot guarantee detection of every overlapping enrollment.
