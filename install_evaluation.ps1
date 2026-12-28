$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$runner = Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'
if (-not (Test-Path -LiteralPath $runner)) { $runner = (Get-Command python).Source }
$evaluationRunner = Join-Path $PSScriptRoot '.venv-eval\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $evaluationRunner)) {
    & $runner -m venv .venv-eval
    if ($LASTEXITCODE -ne 0) { throw '無法建立評估環境' }
}
& $evaluationRunner -m pip install -r requirements-evaluation.txt
if ($LASTEXITCODE -ne 0) { throw '評估套件安裝失敗，請確認網路後重試' }
Write-Host '評估環境已完成。開啟 /quality 的 AI 評估分頁即可執行。'
