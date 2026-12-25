$ErrorActionPreference = "Continue"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$PidFile = Join-Path $RepoRoot "workspace\.studio-pids.json"

if (-not (Test-Path $PidFile)) {
    Write-Output "No studio PID file found at $PidFile"
    exit 0
}

$State = Get-Content -Path $PidFile -Raw | ConvertFrom-Json
$Targets = @()
if ($State.api -and $State.api.pid) { $Targets += @{ name = "api"; pid = [int]$State.api.pid } }
if ($State.worker -and $State.worker.pid) { $Targets += @{ name = "worker"; pid = [int]$State.worker.pid } }
if ($State.web -and $State.web.pid) { $Targets += @{ name = "web"; pid = [int]$State.web.pid } }

foreach ($Target in $Targets) {
    $Proc = Get-Process -Id $Target.pid -ErrorAction SilentlyContinue
    if ($null -ne $Proc) {
        & taskkill /PID $Target.pid /T /F | Out-Null
        Write-Output "Stopped studio $($Target.name) (PID $($Target.pid))"
    } else {
        Write-Output "Studio $($Target.name) (PID $($Target.pid)) was not running"
    }
}

Remove-Item -Path $PidFile -Force -ErrorAction SilentlyContinue
