# One-command start for the ED-02 voice engine and its web client.
#   .\run_ed02.ps1            install deps if needed, start the engine, open the browser
#   .\run_ed02.ps1 -Suite     run the 20-utterance stress suite against a running engine, then write EVAL_REPORT.md
#   .\run_ed02.ps1 -Install   (re)create backend\.venv and install requirements only
param([switch]$Suite, [switch]$Install)
$ErrorActionPreference = 'Stop'
$backend = Join-Path $PSScriptRoot 'backend'
$py = Join-Path $backend '.venv\Scripts\python.exe'
if ($Install -or -not (Test-Path $py)) {
    if (-not (Test-Path $py)) { python -m venv (Join-Path $backend '.venv') }
    & $py -m pip install --upgrade pip
    & $py -m pip install -r (Join-Path $backend 'requirements.txt')
    if ($Install) { exit $LASTEXITCODE }
}
Set-Location $backend
if (-not (Test-Path '.env')) { Copy-Item '.env.example' '.env'; Write-Host 'Created backend\.env from .env.example: add SARVAM_API_KEY (or GROQ_API_KEY / GEMINI_API_KEY for the free stack).' }
if ($Suite) {
    & $py -m ed02.suite
    & $py -m ed02.report
    exit $LASTEXITCODE
}
Start-Process 'http://127.0.0.1:8765'
& $py -m ed02
