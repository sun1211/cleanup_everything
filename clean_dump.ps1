# Launcher for Windows PowerShell: runs clean_dump with the Python launcher or python.
$env:PYTHONPATH = "$PSScriptRoot;$env:PYTHONPATH"
if (Get-Command py -ErrorAction SilentlyContinue) { & py -3 -m cleandump @args; exit $LASTEXITCODE }
if (Get-Command python -ErrorAction SilentlyContinue) { & python -m cleandump @args; exit $LASTEXITCODE }
Write-Error "clean_dump needs Python 3.11 or newer: https://www.python.org/downloads/"
exit 2
