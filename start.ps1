# One-command launcher for MOIL Digital Mine Portal (single-origin 127.0.0.1:8000)
param(
    [switch]$Build,
    [string]$BindHost = "127.0.0.1",
    [int]$Port = 8000
)
$ErrorActionPreference = "Stop"
$env:ENV = "local"
$argsList = @("scripts/start_server.py", "--host", $BindHost, "--port", $Port)
if ($Build) { $argsList += "--build" }
Set-Location -Path $PSScriptRoot
py @argsList
