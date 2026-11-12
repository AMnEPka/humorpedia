[CmdletBinding()]
param(
    [ValidateRange(1024, 65535)][int]$Port = 3104,
    [string]$BackendUrl = 'http://127.0.0.1:3201'
)

# Local public UI preview only. Existing Docker services and databases are not changed.
$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path -Parent $PSScriptRoot
$frontendRoot = Join-Path $taskRoot 'frontend'
$viteFile = Join-Path $frontendRoot 'node_modules/vite/bin/vite.js'
if (-not (Test-Path -LiteralPath $viteFile)) {
    throw 'Frontend dependencies are missing. Install the locked dependencies before starting the pilot.'
}
$nodeCommand = (Get-Command node -ErrorAction Stop).Source
$health = Invoke-WebRequest -UseBasicParsing -Uri ($BackendUrl.TrimEnd('/') + '/api/health') -TimeoutSec 8
if ($health.StatusCode -ne 200) { throw 'The existing public API is unavailable.' }

$pilotEnvironment = @{
    PORT = [string]$Port
    DOCKER_ENV = 'false'
    REACT_APP_USE_API_PROXY = 'true'
    REACT_APP_BACKEND_URL = $BackendUrl.TrimEnd('/')
    REACT_APP_DESIGN_P4_DEFAULT = 'true'
}
$savedEnvironment = @{}
foreach ($name in $pilotEnvironment.Keys) {
    $savedEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
    [Environment]::SetEnvironmentVariable($name, $pilotEnvironment[$name], 'Process')
}
$locationPushed = $false
try {
    Push-Location -LiteralPath $frontendRoot
    $locationPushed = $true
    Write-Host "Design pilot: http://127.0.0.1:$Port/ (add ?design=p4 to re-enable it after classic mode)"
    Write-Host "Classic view: http://127.0.0.1:$Port/?design=classic"
    & $nodeCommand $viteFile --host 127.0.0.1 --port $Port --strictPort
    if ($LASTEXITCODE -ne 0) { throw "Vite exited with code $LASTEXITCODE" }
} finally {
    if ($locationPushed) { Pop-Location }
    foreach ($name in $savedEnvironment.Keys) {
        if ($null -eq $savedEnvironment[$name]) {
            Remove-Item -LiteralPath ('Env:' + $name) -ErrorAction SilentlyContinue
        } else {
            [Environment]::SetEnvironmentVariable($name, $savedEnvironment[$name], 'Process')
        }
    }
}
