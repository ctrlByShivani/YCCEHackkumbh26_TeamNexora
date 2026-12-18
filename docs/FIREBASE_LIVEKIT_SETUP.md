# Firebase configured; LiveKit next

Firebase project: `anuvad-aii`. Application ID: `com.anuvad.in`; Kotlin namespace: `ai.anuvad.app`.

Configured and checked:

- Android Firebase configuration downloaded to `android/app/google-services.json` for the exact package.
- Google provider enabled; matching Android and Web OAuth client entries present.
- Debug SHA-1 and SHA-256 registered in the existing Firebase Android app.
- Backend service account in `backend/.secrets/firebase-admin.json`, referenced by `backend/.env`.
- Existing Sarvam key moved out of `.env.example` into ignored `backend/.env`.
- Input JSON files, environment, service-account files and private directory excluded from Git/source archive. No GitHub upload performed.

This configures authentication; it is not a claim that a student completed the Google sign-in flow.

## LiveKit URL, API key and secret

1. Open [LiveKit Cloud](https://cloud.livekit.io/) and sign in/create your account.
2. Create a project, such as `Anuvad AI`, or open your existing project.
3. In project **Settings**, copy the **Project URL** beginning with `wss://`. See [Connecting to LiveKit](https://docs.livekit.io/intro/basics/connect/).
4. Open the project's **API keys** page and select **Create key**. Give it a clear backend label. Copy the API key and secret when created. The secret is returned only at creation; save it then. See [LiveKit API keys](https://docs.livekit.io/reference/api/projects/keys/).
5. Edit only these existing entries in `D:\ANUVAD AI\backend\.env`:

```dotenv
LIVEKIT_URL="wss://YOUR_PROJECT.livekit.cloud"
LIVEKIT_API_KEY="YOUR_API_KEY"
LIVEKIT_API_SECRET="YOUR_API_SECRET"
```

6. Save the file and restart the backend:

```powershell
Set-Location 'D:\ANUVAD AI\backend'
.\.venv\Scripts\python.exe -m uvicorn server:app --host 127.0.0.1 --port 8000 --no-access-log
```

For the USB-connected phone, use `adb reverse tcp:8000 tcp:8000`, then save `http://127.0.0.1:8000` in the debug app's Backend connection screen. This does not expose the listener publicly. LiveKit WebRTC and Sarvam still need Internet access. For an untethered/public client, configure an actual HTTPS backend URL.

All three LiveKit values must be from the same project. The API secret is used only on the backend to sign short-lived room tokens. Do not paste it into Android resources, BuildConfig, client JSON or `.env.example`.
