param(
    [string]$BindHost = "127.0.0.1",
    [int]$Port = 8000
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..")
Set-Location $RepoRoot
$env:STUDIO_API_HOST = $BindHost
$env:STUDIO_API_PORT = "$Port"
& (Join-Path $RepoRoot ".venv\Scripts\python.exe") -m manhwa_ocr.interfaces.api
