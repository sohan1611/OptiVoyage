#Requires -Version 7.0
[CmdletBinding()]
param([switch]$SkipWeb)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) {
        $python = if ($env:OPTIVOYAGE_PYTHON) { $env:OPTIVOYAGE_PYTHON } else { 'C:\Python314\python.exe' }
        & $python -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw "Virtual environment creation failed (exit $LASTEXITCODE)." }
    }
    & uv sync --all-packages --all-extras
    if ($LASTEXITCODE -ne 0) { throw "uv sync failed (exit $LASTEXITCODE)." }
    if (-not $SkipWeb -and (Test-Path -LiteralPath 'web/package.json')) {
        & pnpm -C web install
        if ($LASTEXITCODE -ne 0) { throw "Web dependency installation failed (exit $LASTEXITCODE)." }
    }
}
catch {
    Write-Error "Setup failed: $_"
    exit 1
}
finally { Pop-Location }
