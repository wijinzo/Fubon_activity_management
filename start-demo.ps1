$ErrorActionPreference = 'Stop'
$demoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$bundledPython = Join-Path $env:USERPROFILE '.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe'
if (Test-Path -LiteralPath $bundledPython) {
    & $bundledPython (Join-Path $demoRoot 'server.py')
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    & python (Join-Path $demoRoot 'server.py')
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 (Join-Path $demoRoot 'server.py')
} else {
    throw 'Python 3.10 or newer is required. Install Python, then run python server.py.'
}
