# Serves a local GGUF model with an OpenAI-compatible API for the ED-02 engine (no cloud, no key).
#   .\run_local_llm.ps1                 start http://127.0.0.1:1234/v1 on backend\models\llm\*.gguf
#   .\run_local_llm.ps1 -Stop           stop it
# Then set ED02_LOCAL_LLM_URL=http://127.0.0.1:1234/v1 (and ED02_LLM=local to pin it) in backend\.env.
param([string]$Model = "", [int]$Port = 1234, [int]$GpuLayers = -1, [switch]$Stop)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$pidFile = "$PSScriptRoot\models\llm\server.pid"
function Stop-Tree([int]$id) {
    Get-CimInstance Win32_Process -Filter "ParentProcessId = $id" -ErrorAction SilentlyContinue | ForEach-Object { Stop-Tree $_.ProcessId }
    Stop-Process -Id $id -Force -ErrorAction SilentlyContinue
}
if (Test-Path $pidFile) { $old = Get-Content $pidFile | Select-Object -First 1; if ($old) { Stop-Tree ([int]$old) }; Remove-Item $pidFile -ErrorAction SilentlyContinue }
Get-NetTCPConnection -LocalPort $Port -ErrorAction SilentlyContinue | Where-Object { $_.OwningProcess -gt 4 } | ForEach-Object { Stop-Tree $_.OwningProcess }
if ($Stop) { exit 0 }
if (-not $Model) { $Model = (Get-ChildItem "$PSScriptRoot\models\llm\*.gguf" | Sort-Object Length | Select-Object -Last 1).FullName }
if (-not $Model) { throw 'No .gguf model in backend\models\llm. See backend\ed02\README.md (local LLM).' }
# the pip NVIDIA wheels (cuBLAS, cuDNN, cudart) are not on PATH on Windows
$site = Join-Path $PSScriptRoot '.venv\Lib\site-packages\nvidia'
if (Test-Path $site) { $env:PATH = ((Get-ChildItem "$site\*\bin" -Directory | ForEach-Object { $_.FullName }) -join ';') + ';' + $env:PATH }
$args = @('-m', 'llama_cpp.server', '--model', $Model, '--host', '127.0.0.1', '--port', $Port, '--n_gpu_layers', $GpuLayers,
          '--n_ctx', 4096, '--n_batch', 512, '--chat_format', 'chatml', '--model_alias', 'local')
$p = Start-Process -FilePath "$PSScriptRoot\.venv\Scripts\python.exe" -ArgumentList $args -WorkingDirectory $PSScriptRoot -PassThru -WindowStyle Hidden -RedirectStandardError "$PSScriptRoot\models\llm\server.log"
$p.Id | Set-Content $pidFile
Write-Output "local LLM pid $($p.Id) on http://127.0.0.1:$Port/v1 ($(Split-Path $Model -Leaf))"
