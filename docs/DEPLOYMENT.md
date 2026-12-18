# Deployment & Operations Guide

## 1. LiveKit Cloud Setup & Regional Benchmarking
1. Create a LiveKit Cloud project in the nearest Indian/South-Asia edge region (e.g., **Mumbai** or **Singapore**).
2. Copy `LIVEKIT_URL` (`wss://<project>.livekit.cloud`), `LIVEKIT_API_KEY`, and `LIVEKIT_API_SECRET` into `backend/.env` and `VITE_LIVEKIT_URL` into `.env`.
3. Benchmark regional RTT from your Azure VM (`curl -w "%{time_connect}\n" https://<project>.livekit.cloud`) and choose the lowest-RTT region co-located near Sarvam's Indian API endpoints.

## 2. Sarvam AI Setup
1. Obtain a `SARVAM_API_KEY` from the Sarvam developer portal with access to `saaras:v4`, `bulbul:v4-flash`, and `sarvam-105b-conversations`.
2. Keep `SARVAM_API_KEY` strictly in `backend/.env` — never expose it to `VITE_*` variables.
3. Verify speaker names against `backend/.venv/Lib/site-packages/livekit/plugins/sarvam/models.py` (`ishita_mr_conversational`, `ishita_hi_edtech`, `aparna_en_edtech`).

## 3. Firebase Authentication Setup (No Paid Plan Required)
1. Create a Firebase project on the free Spark plan and enable **Authentication -> Sign-in method -> Google**.
2. Add your local (`localhost`) and production Vercel domain (`your-app.vercel.app`) to **Authentication -> Settings -> Authorized domains**.
3. Copy the public Web App config (`VITE_FIREBASE_API_KEY`, `VITE_FIREBASE_AUTH_DOMAIN`, `VITE_FIREBASE_PROJECT_ID`, `VITE_FIREBASE_APP_ID`) to frontend `.env`.
4. Generate a Firebase Admin SDK service account JSON (keep outside git; never commit!) and pass via `FIREBASE_SERVICE_ACCOUNT_PATH` or `FIREBASE_SERVICE_ACCOUNT_JSON` in `backend/.env`.
5. Set `ALLOW_GUEST_MODE=false` / `VITE_ENABLE_GUEST_MODE=false` in strict classroom deployments if you want Google sign-in enforced without guest rooms.

## 4. Static Frontend on Vercel
1. Connect the repository root to Vercel.
2. `vercel.json` is preconfigured with:
   - `buildCommand: "npm run build"`, `outputDirectory: "dist"`
   - SPA rewrites (`/(.*) -> /index.html`)
   - Security headers (`Permissions-Policy: microphone=(self)`, `X-Frame-Options: DENY`)
3. Set `VITE_API_BASE_URL` to your Azure VM HTTPS endpoint (e.g., `https://api.anuvad.yourdomain.com`) and `VITE_LIVEKIT_URL`.

## 5. Persistent Backend & Voice Agent on Azure VM
Why an always-running VM instead of serverless? Voice WebSockets, Silero VAD weights, and LiveKit worker room connections cannot tolerate serverless cold-start delays.

1. Provision an Ubuntu 24.04 LTS VM (minimum 2 vCPU / 4 GB RAM, open ports `80`, `443`, `22`) in **Central India (Pune)** or **South India (Chennai)**.
2. Clone the repo and create `backend/.env` from `backend/.env.example`.
3. Export `API_DOMAIN=api.anuvad.yourdomain.com` and launch:
   ```bash
   docker compose up -d --build
   ```
4. `docker-compose.yml` runs:
   - `api`: FastAPI + Uvicorn with `/api/health` Docker healthcheck and `restart: unless-stopped`.
   - `agent`: Persistent `python -m agent.worker start` LiveKit Agents worker.
   - `caddy`: Automatic HTTPS TLS termination with `deploy/Caddyfile`.

## 6. Local Laptop Fallback
If running entirely on a laptop for hackathon demos:
1. Run `uvicorn app.main:app --port 8000` and `python -m agent.worker dev`.
2. Run `npm run dev` (`http://localhost:5173`).
3. Ensure `CORS_ORIGINS=http://localhost:5173` in `backend/.env`.

## 7. Smoke Test
Run after starting the FastAPI server:
```bash
cd backend
python scripts/smoke_test.py --base-url http://localhost:8000
```
