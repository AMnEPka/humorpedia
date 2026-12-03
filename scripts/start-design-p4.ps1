# Compatibility entry point for old local bookmarks and instructions.
# The public design is part of the primary Docker stack.
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$sync = Join-Path $PSScriptRoot 'dev-sync.ps1'
& $sync -Auto
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host 'Humorpedia: http://localhost:3000/'
