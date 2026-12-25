param(
    [string]$ApiHost = "127.0.0.1",
    [int]$ApiPort = 8000,
    [string]$WebHost = "127.0.0.1",
    [int]$WebPort = 4200
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$PidFile = Join-Path $RepoRoot "workspace\.studio-pids.json"
$LogDir = Join-Path $RepoRoot "workspace\logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

$PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$WebRoot = Join-Path $RepoRoot "apps\studio-web"
$env:STUDIO_API_HOST = $ApiHost
$env:STUDIO_API_PORT = "$ApiPort"

$ApiProc = Start-Process -FilePath $PythonExe `
    -ArgumentList @("-m", "manhwa_ocr.interfaces.api") `
    -WorkingDirectory $RepoRoot `
    -RedirectStandardOutput (Join-Path $LogDir "studio-api.log") `
    -RedirectStandardError (Join-Path $LogDir "studio-api.err.log") `
    -PassThru -NoNewWindow

$WorkerProc = Start-Process -FilePath $PythonExe `
    -ArgumentList @("-m", "manhwa_ocr.interfaces.worker.main") `
    -WorkingDirectory $RepoRoot `
    -RedirectStandardOutput (Join-Path $LogDir "studio-worker.log") `
    -RedirectStandardError (Join-Path $LogDir "studio-worker.err.log") `
    -PassThru -NoNewWindow

$WebProc = Start-Process -FilePath "npm.cmd" `
    -ArgumentList @("start", "--", "--host", $WebHost, "--port", "$WebPort") `
    -WorkingDirectory $WebRoot `
    -RedirectStandardOutput (Join-Path $LogDir "studio-web.log") `
    -RedirectStandardError (Join-Path $LogDir "studio-web.err.log") `
    -PassThru -NoNewWindow

$State = @{
    started_at = (Get-Date).ToUniversalTime().ToString("o")
    api = @{ pid = $ApiProc.Id; url = "http://${ApiHost}:${ApiPort}" }
    worker = @{ pid = $WorkerProc.Id }
    web = @{ pid = $WebProc.Id; url = "http://${WebHost}:${WebPort}" }
}

$State | ConvertTo-Json -Depth 4 | Set-Content -Path $PidFile -Encoding UTF8
Write-Output "Studio started. API=http://${ApiHost}:${ApiPort} (PID $($ApiProc.Id)) | Worker (PID $($WorkerProc.Id)) | Web=http://${WebHost}:${WebPort} (PID $($WebProc.Id))"
