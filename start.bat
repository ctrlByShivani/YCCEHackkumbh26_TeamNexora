@echo off
setlocal
echo ============================================
echo  Starting Tutor AI (Frontend + Backend)
echo ============================================

if not exist ".env" (
  if exist ".env.example" (
    copy ".env.example" ".env" >nul
    echo [WARN] .env did not exist; created from .env.example. Configure API keys in .env for live AI sessions.
  )
)

echo Backend:  http://localhost:8000
echo Health:   http://localhost:8000/health
echo Frontend: http://localhost:5173
echo.

call npm run dev
endlocal
