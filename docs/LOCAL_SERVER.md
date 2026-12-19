# Automatic local backend

The backend listens only on **127.0.0.1:8000**. The debug app defaults to `http://127.0.0.1:8000`; ADB USB reverse routes phone requests to this laptop. Audio media still uses the configured LiveKit cloud room and Sarvam streaming services, so Internet is required.

Configured on this Windows account:

- Startup shortcut: `Anuvad AI Local Backend.lnk` in the user's Windows Startup folder.
- Launcher: `tools/start-local-backend.ps1`, which starts a hidden single-instance supervisor.
- Supervisor: `backend/local_runner.py`, which restarts Uvicorn after process failure and restores the USB mapping every few seconds.
- Private runtime status/logs: `backend/.runtime/`, excluded from Git/source ZIP.
- SDK/Sarvam/LiveKit/Firebase secrets: `backend/.env` and `backend/.secrets/`, also excluded.

```powershell
Set-Location 'D:\ANUVAD AI'
.\tools\start-local-backend.ps1
```

The launcher reuses an existing supervisor rather than spawning another. To enable login startup on another machine after installing the requirements, run `tools/enable-local-autostart.ps1`. To disable login startup, remove only the named Anuvad shortcut from the Windows Startup folder. Runtime processes can be stopped from Task Manager using the PIDs in `.runtime/status.json`.

Connect the authorized phone over USB with USB debugging enabled. With exactly one connected Android device, the bridge selects it automatically. If multiple devices/emulators are attached, set `ANDROID_DEVICE_SERIAL` in the private `.env`. The bridge does not expose a public network port. An untethered client requires an actual reachable HTTPS backend deployment.

`tools/check-local-autostart.ps1` verified both recovery cases: it stopped only the Uvicorn child owned by this supervisor and observed a new healthy process; it removed only its TCP 8000 USB reverse mapping and observed automatic repair. This verifies process/bridge recovery, not automatic restoration of an interrupted lesson after a server crash. The app releases microphone capture and asks for a new classroom when the tutor leaves.

## Noise and accuracy changes

Android capture uses the SDK's software WebRTC noise suppressor rather than stacking OEM noise suppression, plus AEC, high-pass filtering, gain control and typing-noise detection. Local interruption requires sustained AEC-processed speech. Server Silero uses a 150 ms minimum speech duration and 0.65 start threshold; Saaras uses a 180 ms minimum with a 0.6 threshold and 400 ms endpoint silence. These choices trade sensitivity/endpointing delay against short noise triggers; no sub-300 ms acoustic result is claimed.

The Silero model is prewarmed and shared safely through independent per-stream state. Synthetic fan/noise/transient tests triggered zero starts under both old and new settings; this does **not** prove improved classroom false-trigger rates. A real WebRTC smoke also recognized/spoke a response with 10 dB synthetic broadband noise. Foreground-only microphone release is retained; the screen stays awake only during an active classroom.

Automatic context uses immediate conservative speech cues followed by cancellable model refinement alongside speech output. It updates recognition hints and displays subject/topic without adding a classification network round trip before the first spoken response. Ambiguous follow-ups retain context instead of inventing a new subject. Short formula answers still schedule a native smartboard update.

For reproducible live smoke checks (these use real provider services):

```powershell
backend\.venv\Scripts\python.exe backend\check_live_services.py
backend\.venv\Scripts\python.exe backend\check_room_pipeline.py
backend\.venv\Scripts\python.exe backend\check_accuracy_noise.py
```

All generated speech/noise is synthetic and remains in memory. These checks are separate from the consented twenty-utterance official suite and from actual handset/acoustic latency measurements.
