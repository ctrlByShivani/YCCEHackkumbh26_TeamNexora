@echo off
setlocal
echo ============================================
echo  Tutor AI - Windows Setup
echo ============================================

where node >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Node.js is not installed. Please install Node.js 20+ from https://nodejs.org/
  exit /b 1
)

if not exist ".env" (
  copy ".env.example" ".env" >nul
  echo [INFO] Created .env from .env.example.
  echo [INFO] Please add your GEMINI_API_KEY and/or GROQ_API_KEY in .env before starting a live session.
)

echo [1/3] Installing backend dependencies...
call npm install --prefix backend
if errorlevel 1 (
  echo [ERROR] Failed to install backend dependencies.
  exit /b 1
)

echo [2/3] Installing frontend dependencies...
call npm install --prefix frontend
if errorlevel 1 (
  echo [ERROR] Failed to install frontend dependencies.
  exit /b 1
)

echo [3/3] Syncing local Silero VAD & ONNX Runtime Web assets...
call npm run sync-assets --prefix frontend
if errorlevel 1 (
  echo [ERROR] Failed to sync VAD/ONNX assets.
  exit /b 1
)

echo.
echo [SUCCESS] Setup complete!
echo Next steps:
echo   1. Open .env and paste your free-tier GEMINI_API_KEY (and optional GROQ_API_KEY).
echo   2. Run start.bat (or "npm run dev") to launch the Tutor AI app.
echo      Frontend: http://localhost:5173
echo      Backend:  http://localhost:8000
echo      Health:   http://localhost:8000/health
endlocal
