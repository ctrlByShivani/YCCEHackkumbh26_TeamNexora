# Starts (or restarts) the ED-02 engine in its own process and records the PID in ed02/server.pid.
#   .\run_ed02_server.ps1                      start on the configured providers
#   .\run_ed02_server.ps1 -Env "ED02_TTS=edge"  start with extra environment (semicolon-separated)
#   .\run_ed02_server.ps1 -Stop                 stop the engine started by this script
param([string]$Env = "", [switch]$Stop)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$pidFile = "$PSScriptRoot\ed02\server.pid"
function Stop-Tree([int]$id) {
    # the venv python.exe is a stub that runs the real interpreter as a child: stop both
    Get-CimInstance Win32_Process -Filter "ParentProcessId = $id" -ErrorAction SilentlyContinue |
        ForEach-Object { Stop-Tree $_.ProcessId }
    Stop-Process -Id $id -Force -ErrorAction SilentlyContinue
}
if (Test-Path $pidFile) {
    $old = Get-Content $pidFile | Select-Object -First 1
    if ($old) { Stop-Tree ([int]$old) }
    Remove-Item $pidFile -ErrorAction SilentlyContinue
}
Get-NetTCPConnection -LocalPort 8765 -ErrorAction SilentlyContinue |
    Where-Object { $_.OwningProcess -gt 4 } | ForEach-Object { Stop-Tree $_.OwningProcess }
Start-Sleep -Milliseconds 800
if ($Stop) { exit 0 }
foreach ($kv in ($Env -split ';' | Where-Object { $_ })) { $k, $v = $kv -split '=', 2; Set-Item -Path "env:$k" -Value $v }
$p = Start-Process -FilePath "$PSScriptRoot\.venv\Scripts\python.exe" -ArgumentList '-m', 'ed02' -WorkingDirectory $PSScriptRoot -PassThru -WindowStyle Hidden -RedirectStandardError "$PSScriptRoot\ed02\server.log"
$p.Id | Set-Content $pidFile
Write-Output $p.Id
