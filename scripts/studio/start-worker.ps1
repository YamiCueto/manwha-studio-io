param(
    [double]$PollInterval = 1.0,
    [int]$LeaseSeconds = 60,
    [double]$HeartbeatInterval = 15.0
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..")
Set-Location $RepoRoot
& (Join-Path $RepoRoot ".venv\Scripts\python.exe") -m manhwa_ocr.interfaces.worker.main --poll-interval $PollInterval --lease-seconds $LeaseSeconds --heartbeat-interval $HeartbeatInterval
