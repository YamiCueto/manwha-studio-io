param(
    [string]$BindHost = "127.0.0.1",
    [int]$Port = 4200
)

$ErrorActionPreference = "Stop"
$WebRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..\apps\studio-web")
Set-Location $WebRoot
& npm start -- --host $BindHost --port $Port
