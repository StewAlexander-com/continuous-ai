$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
if ($args -contains "--dry-run") {
    & .\.venv\Scripts\python.exe bootstrap.py setup --dry-run
    exit $LASTEXITCODE
}
$found = $false
foreach ($ver in "3.13","3.12","3.11") {
    if ((Get-Command py -ErrorAction SilentlyContinue) -and (py "-$ver" -c "print('yes')" 2>$null) -eq "yes") {
        py "-$ver" -m venv .venv
        $found = $true
        break
    }
}
if (!$found) {
    python -c "import sys;sys.exit(not ((3,11)<=sys.version_info[:2]<=(3,13)))"
    if ($LASTEXITCODE) { throw "Install Python 3.11–3.13." }
    python -m venv .venv
}
if ($LASTEXITCODE) { throw "Cannot create local Python environment." }
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
if ($LASTEXITCODE) { throw "Dependency installation failed." }
& .\.venv\Scripts\python.exe bootstrap.py setup @args
if ($LASTEXITCODE -eq 0) { Write-Host "Double-click Aida.cmd to open or reopen Aida. Keep Ollama running for replies." }
exit $LASTEXITCODE
