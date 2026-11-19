#Requires -Version 7.0
[CmdletBinding()]
param([switch]$Python, [switch]$Web, [switch]$Fast)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$results = [System.Collections.Generic.List[object]]::new()

function Invoke-Check {
    param([string]$Name, [string]$Executable, [string[]]$Arguments)
    $timer = [System.Diagnostics.Stopwatch]::StartNew()
    $passed = $false
    try {
        & $Executable @Arguments
        $passed = $LASTEXITCODE -eq 0
    }
    catch { Write-Warning "${Name}: $_" }
    finally {
        $timer.Stop()
        $results.Add([pscustomobject]@{
            Step = $Name
            Result = if ($passed) { 'PASS' } else { 'FAIL' }
            Seconds = [math]::Round($timer.Elapsed.TotalSeconds, 2)
        })
    }
}

Push-Location $root
try {
    $both = -not $Python -and -not $Web
    if ($Python -or $both) {
        $exe = Join-Path $root '.venv\Scripts\python.exe'
        Invoke-Check 'ruff check' $exe @('-m', 'ruff', 'check', '.')
        Invoke-Check 'ruff format' $exe @('-m', 'ruff', 'format', '--check', '.')
        Invoke-Check 'mypy' $exe @('-m', 'mypy')
        $pytestArgs = @('-m', 'pytest', '-q')
        if ($Fast) { $pytestArgs += @('-m', 'not slow') }
        Invoke-Check 'pytest' $exe $pytestArgs
    }
    if (($Web -or $both) -and (Test-Path -LiteralPath 'web/package.json')) {
        foreach ($step in @('lint', 'typecheck', 'test', 'build')) {
            Invoke-Check "web $step" 'pnpm' @('-C', 'web', $step)
        }
    }
    $results | Format-Table -AutoSize
    $failed = @($results | Where-Object Result -eq 'FAIL').Count -gt 0
}
finally { Pop-Location }
if ($failed) { exit 1 }
exit 0
