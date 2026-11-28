$ErrorActionPreference = 'Stop'
$projectDirectory = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectDirectory
docker compose up -d --build
if ($LASTEXITCODE -ne 0) { throw 'ClipFactory startup failed' }
