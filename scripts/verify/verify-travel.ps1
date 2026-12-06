param(
    [ValidateSet('Offline','Live')][string]$Mode = 'Offline',
    [string]$Python = 'python',
    [string]$BaseUrl = 'http://127.0.0.1:8000',
    [switch]$AllowExternalCalls
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$env:PYTHONIOENCODING = 'utf-8'
if ($Mode -eq 'Live' -and -not $AllowExternalCalls) {
    throw 'Live 模式会调用地图与模型，请明确添加 -AllowExternalCalls。'
}
Push-Location $projectRoot
try {
    if ($Mode -eq 'Offline') {
        Push-Location (Join-Path $projectRoot 'backend')
        try { & $Python -m unittest discover -s tests -p test_travel_offline.py -v }
        finally { Pop-Location }
    } else {
        & $Python (Join-Path $PSScriptRoot 'verify_travel_live.py') --base-url $BaseUrl --allow-external-calls
    }
    if ($LASTEXITCODE -ne 0) { throw "验证未通过，退出码 $LASTEXITCODE" }
} finally { Pop-Location }
