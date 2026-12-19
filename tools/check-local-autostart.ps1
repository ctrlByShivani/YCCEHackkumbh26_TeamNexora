$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$statusPath = Join-Path $repoRoot 'backend\.runtime\status.json'
$initial = Get-Content -LiteralPath $statusPath -Raw | ConvertFrom-Json
if (-not $initial.healthy -or -not $initial.backend_pid) { throw 'Local backend is not ready for its restart test.' }
$child = Get-CimInstance Win32_Process -Filter ('ProcessId = ' + $initial.backend_pid)
if ($child.ParentProcessId -ne $initial.supervisor_pid -or $child.CommandLine -notlike '*uvicorn*server:app*') { throw 'Refusing to stop a process not owned by the Anuvad supervisor.' }
Stop-Process -Id $initial.backend_pid
$recovered = $null
for ($attempt=0; $attempt -lt 100; $attempt++) {
    Start-Sleep -Milliseconds 500
    $status = Get-Content -LiteralPath $statusPath -Raw | ConvertFrom-Json
    if ($status.healthy -and $status.backend_pid -and $status.backend_pid -ne $initial.backend_pid) { $recovered=$status; break }
}
if (-not $recovered) { throw 'Automatic backend restart failed.' }
$adbPath = Join-Path $env:ANDROID_HOME 'platform-tools\adb.exe'
$devices = & $adbPath devices
$deviceLines = @($devices | Where-Object { $_ -match '^\S+\s+device$' })
$phoneLines = @($deviceLines | Where-Object { $_ -notmatch '^emulator-' })
if ($phoneLines.Count -eq 1) { $deviceLines=$phoneLines }
$bridgeRestored = $false
if ($deviceLines.Count -eq 1) {
    $serial = ($deviceLines[0] -split '\s+')[0]
    & $adbPath -s $serial reverse --remove tcp:8000 | Out-Null
    for ($attempt=0; $attempt -lt 20; $attempt++) {
        Start-Sleep -Milliseconds 500
        $mapping = & $adbPath -s $serial reverse --list
        if ($mapping -match 'tcp:8000 tcp:8000') { $bridgeRestored=$true; break }
    }
    if (-not $bridgeRestored) { throw 'USB reverse mapping was not restored automatically.' }
}
$shortcut = Join-Path ([Environment]::GetFolderPath('Startup')) 'Anuvad AI Local Backend.lnk'
$result = [ordered]@{ supervisor_running=$true; automatic_restart_verified=$true; usb_reverse_repair_verified=$bridgeRestored; windows_login_shortcut_present=(Test-Path -LiteralPath $shortcut); url='http://127.0.0.1:8000'; previous_backend_pid=$initial.backend_pid; current_backend_pid=$recovered.backend_pid }
$result | ConvertTo-Json | Set-Content -Encoding UTF8 -LiteralPath (Join-Path $repoRoot 'deliverables\local-autostart-check.json')
$result | ConvertTo-Json
