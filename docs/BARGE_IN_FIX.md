# Native interruption regression fix in 1.1.1

The user reported that 1.1.0 reduced speed/recognition quality and did not interrupt reliably. Historical synthetic passes are not evidence that this human report was resolved.

Implemented in the existing native app and backend:

- VoiceLock no longer disables the client's fast interruption path. WebRTC's speech indication can provisionally mute playback locally after sustained speech without waiting for ECAPA or a server round trip.
- The tutor's actual speaking state is also used; interruption no longer depends on a remote audio-level header being nonzero.
- A tested playback state machine rejects old sequence/turn events. A late `speaking` event cannot undo a provisional mute. Confirmation advances the generation fence; rejection/timeout resumes safely without confirming the speaker.
- An explicit **Stop speaking and listen** button cancels the current generation even while speaker identity is uncertain. It does not bypass verification when accepting the next spoken question.
- ECAPA verification uses actual sample counts and never requests a window shorter than its 6,400-sample minimum. The recent-speaker path had attempted 320 ms against a 400 ms minimum, producing a stream error on later turns; that regression is covered by a test.
- Balanced mode uses independent raw-speech VAD and verification so an extractor silence mistake does not automatically discard quiet student speech. The noise-floor estimator does not learn active student speech as background noise. Strict mode remains more selective; neither mode guarantees separation of every overlap.
- Input language detection is automatic; the selected output language remains respected. Per-language TTS voices are selected by default. STT endpointing retains a 400 ms silence boundary to avoid trading question completeness for a lower artificial latency number.
- Spoken number/unit forms and Unicode superscripts are normalized inside the deterministic calculator. Raw transcripts are not silently rewritten to invent missing quantities.
- Obsolete generation errors are fenced as well as obsolete audio/visual events. A provider cleanup exception from a cancelled answer cannot put the new turn into an error state.

Validation: `barge-fix-build.log`, `barge-fix-backend-tests.log`, `barge-fix-ui-tests.log`, `barge-fix-live-room.log`, `voicelock-live-room-check.json` and `concept-speech-check.json` in `deliverables/`. The real RTC smoke uses synthetic speech and checks background rejection, primary acceptance, continued generation during background speech and confirmed barge-in cancellation. It does not measure physical handset cutoff.

Local diagnostic snapshots under `backend/.runtime/` contain only state, counts, score/threshold and stage timings. They exclude audio, transcript text, speaker vectors and credentials; they are not packaged or uploaded. The human handset retest is required before describing the reported regression as resolved in real use.
