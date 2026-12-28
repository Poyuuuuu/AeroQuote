$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$pythonRunner = $null
$candidates = @((Join-Path $PSScriptRoot '.venv\Scripts\python.exe'), (Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'))
foreach ($candidate in $candidates) {
    if (-not (Test-Path -LiteralPath $candidate)) { continue }
    & $candidate -c 'try:
 import pip
except ImportError:
 raise SystemExit(1)'
    if ($LASTEXITCODE -eq 0) { $pythonRunner=$candidate; break }
}
if (-not $pythonRunner) {
    $found=Get-Command python -ErrorAction SilentlyContinue
    if (-not $found) { $found=Get-Command py -ErrorAction SilentlyContinue }
    if (-not $found) { throw 'Install Python 3.11 or newer first.' }
    $pythonRunner=$found.Source
}
$localDependencies=Join-Path $PSScriptRoot '.test-deps'
if (Test-Path -LiteralPath $localDependencies) { $env:PYTHONPATH=$localDependencies }
& $pythonRunner -c 'try:
 import streamlit, flask, ezdxf, fitz, shapely, matplotlib
except Exception:
 raise SystemExit(1)'
if ($LASTEXITCODE -ne 0) {
    & $pythonRunner -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
}
Write-Host 'Streamlit: http://127.0.0.1:8501/  Ctrl+C to stop.'
& $pythonRunner -m streamlit run streamlit_app.py --server.address 127.0.0.1 --server.port 8501 --global.developmentMode false
