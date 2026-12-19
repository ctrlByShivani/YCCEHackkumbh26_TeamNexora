# Asset provenance

All included artwork was authored locally for Anuvad AI; no stock images, remote image URLs or reference branding are bundled.

| Asset | Implementation | Origin |
|---|---|---|
| Adaptive launcher | `res/drawable/ic_wave.xml`, adaptive icon XML | Original orange waveform forming A on charcoal, VectorDrawable paths |
| Monochrome icon | `res/drawable/ic_notification.xml` | Original waveform silhouette |
| Wordmark | `ui/Design.kt` `Wordmark`/`WaveMark` | Native text plus original Canvas line art |
| Empty history | `ui/Design.kt` `NotebookArt` | Original book + waveform Canvas paths |
| Onboarding | `WaveMark`, notebook and Material outline microphone | Original vector composition; Material outline icon library |
| Live waveform | `AudioWave` Canvas | Actual LiveKit local/remote levels, bounded 20 Hz updates; stationary during silence |
| Typeface | Android system sans/fallback | Platform font; system Devanagari fallback; no third-party font download |
| Outline controls | AndroidX Material icons | Apache-2.0 Material icon library dependency |

The user-supplied Wavelogs reference informed white/pale-gray surfaces, generous rounded cards, orange audio strokes, black controls and a floating navigation pill. Its branding, meeting content, iOS system bars, subscriptions and sample metrics were not copied. All app text remains native selectable/accessible text rather than baked artwork.
