#Requires -Version 5.1
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    if (Test-Path -LiteralPath '.venv\Scripts\python.exe') {
        & '.\.venv\Scripts\python.exe' -m config.windows_start @args
    } elseif (Get-Command py.exe -ErrorAction SilentlyContinue) {
        & py.exe -3 -m config.windows_start @args
    } else {
        & python.exe -m config.windows_start @args
    }
    $result = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $result
