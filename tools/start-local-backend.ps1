$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$backendRoot = Join-Path $repoRoot 'backend'
$pythonPath = Join-Path $backendRoot '.venv\Scripts\python.exe'
$runnerPath = Join-Path $backendRoot 'local_runner.py'
$runtimeRoot = Join-Path $backendRoot '.runtime'
if (-not (Test-Path -LiteralPath $pythonPath)) { throw 'Create the backend virtual environment and install requirements first.' }
New-Item -ItemType Directory -Force -Path $runtimeRoot | Out-Null
$statusPath = Join-Path $runtimeRoot 'status.json'
if (Test-Path -LiteralPath $statusPath) {
    $status = Get-Content -LiteralPath $statusPath -Raw | ConvertFrom-Json
    $existingProcess = Get-CimInstance Win32_Process -Filter ('ProcessId = ' + $status.supervisor_pid) -ErrorAction SilentlyContinue
    if ($existingProcess -and $existingProcess.CommandLine -like '*local_runner.py*') {
        Write-Output 'Anuvad AI local supervisor is already running.'
        return
    }
}
Start-Process -FilePath $pythonPath -ArgumentList ('"' + $runnerPath + '"') -WorkingDirectory $backendRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $runtimeRoot 'supervisor-out.log') -RedirectStandardError (Join-Path $runtimeRoot 'supervisor-error.log')
Write-Output 'Anuvad AI local supervisor started. URL: http://127.0.0.1:8000'
