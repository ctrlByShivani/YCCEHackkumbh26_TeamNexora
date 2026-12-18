# Live device gates — NOT RUN

Use a real supported Android handset and configured HTTPS/WSS/Firebase/Sarvam stack. Record device model, Android version, backend commit/version and region, provider models, audio route, network RTT/loss, consent and clock/capture provenance. Do not treat the headless emulator UI tests as microphone or acoustic tests.

1. Sign in with real Google account; cancel sign-in, revoke token, restore account, sign out.
2. Ask the twenty recorded code-mixed Marathi/Hindi questions and several unseen STEM questions; manually verify equations, units, English terminology and explanations.
3. Observe continuous microphone capture while the tutor speaks. Interrupt mid-sentence; independently capture speech onset to actual speaker silence. Count stale speech after cutoff, including in-flight RTP.
4. Test noise-only and echo-only intervals at measured 10 dB SNR, with known time labels. Count false VAD triggers per minute and per interval; never equate rejected data packets with stale audio.
5. Update glossary mid-session; inspect Saaras `config.updated` and raw STT spelling. Compare the identical audio without hints. The current plugin queues provider updates; the app does not claim acoustic confirmation of application.
6. Disable network, restore Wi-Fi, switch mobile/Wi-Fi, expire token and inject packet loss. Confirm reconnection or actionable error, a single microphone track, fresh turn fencing and no previous turn visuals. Reconnection does not silently restart the question.
7. Deny microphone permission, deny permanently, revoke in settings, receive a phone call, connect Bluetooth and wired headset, change audio route, mute/unmute. Check audio focus/mode restoration after end.
8. Rotate during capture, background the app, lock screen, kill process and return. Confirm microphone privacy indicator clears outside foreground session. No background voice service is implemented.
9. Enable/disable local history; inspect saved session, search, delete one, clear all and sign out. No raw audio should be written by the app or engine.
10. Test 320 dp and tablet widths, landscape, large fonts, light/dark themes and TalkBack. Verify the end-session/microphone controls remain reachable with the keyboard open.
11. Capture cold start with `am start -W`, `dumpsys gfxinfo`, memory/CPU and Perfetto while actually streaming. Battery and real device performance remain unmeasured until that run.

Targets, not results: TTFA nearest-rank p50 <900 ms / p95 <1500 ms over all twenty utterances; cutoff <300 ms; zero stale audio. Include failures/timeouts and distinguish server first-frame proxy from actual audible output.
