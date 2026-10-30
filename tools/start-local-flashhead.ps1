param([switch]$CheckOnly)

$ErrorActionPreference = 'Stop'
if (-not $env:SystemRoot) { $env:SystemRoot = 'C:\Windows' }
if (-not $env:windir) { $env:windir = $env:SystemRoot }
if (-not $env:ComSpec) { $env:ComSpec = Join-Path $env:SystemRoot 'System32\cmd.exe' }

$project = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$python = Join-Path $project '.venv-avatar\Scripts\python.exe'
$tokenFile = Join-Path $project 'backend\avatar_runtime\.local-avatar-token'
$data = Join-Path (Split-Path $project -Parent) 'miaoban-flashhead-data'
if (-not (Test-Path -LiteralPath $python)) { throw '缺少 .venv-avatar Python 环境' }
if (-not (Test-Path -LiteralPath $tokenFile)) { throw '请先运行 tools/start-local-avatar.ps1 创建本机令牌' }
$env:MIAOBAN_AVATAR_RUNTIME_TOKEN = [System.IO.File]::ReadAllText($tokenFile).Trim()
$env:MIAOBAN_FLASHHEAD_DATA = $data
$env:FLASHHEAD_COMPILE_MODEL = '0'
$env:FLASHHEAD_COMPILE_VAE = '0'
New-Item -ItemType Directory -Path $data -Force | Out-Null

Push-Location $project
try {
  if ($CheckOnly) {
    & $python -c "from backend.flashhead_runtime.main import _weights_ready; import torch; print({'weights_ready': _weights_ready(), 'cuda': torch.cuda.is_available()})"
    return
  }
  Write-Host '喵伴 FlashHead 试验服务启动于端口 18081；手机设备页选择 FlashHead 即可尝试。'
  & $python -m uvicorn backend.flashhead_runtime.main:app --host 0.0.0.0 --port 18081 --workers 1
  if ($LASTEXITCODE -ne 0) { throw "FlashHead 服务退出：$LASTEXITCODE" }
} finally {
  Pop-Location
}
