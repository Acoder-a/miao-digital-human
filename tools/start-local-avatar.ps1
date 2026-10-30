param([switch]$NoLaunch)

$ErrorActionPreference = 'Stop'
if (-not $env:SystemRoot) { $env:SystemRoot = 'C:\Windows' }
if (-not $env:windir) { $env:windir = $env:SystemRoot }
if (-not $env:ComSpec) { $env:ComSpec = Join-Path $env:SystemRoot 'System32\cmd.exe' }

$project = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$runtime = Join-Path $project 'backend\avatar_runtime'
# OpenCV 的 Windows 文件写入路径需要纯 ASCII；用户项目目录可能包含中文。
$data = Join-Path (Split-Path $project -Parent) 'miaoban-avatar-data'
$models = Join-Path $project 'third_party\openavatarchat-extract\OpenAvatarChat-main\models'
$source = Join-Path $project 'third_party\openavatarchat-extract\OpenAvatarChat-main\src'
$tokenFile = Join-Path $runtime '.local-avatar-token'
$buildConfig = Join-Path $runtime '.local-avatar-build.json'
$python = Join-Path $project '.venv-avatar\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw '缺少数字人 Python 环境：.venv-avatar' }
if (-not (Test-Path -LiteralPath $models)) { throw '缺少 MuseTalk 模型目录' }

if (-not (Test-Path -LiteralPath $tokenFile)) {
  $random = [byte[]]::new(32)
  [System.Security.Cryptography.RandomNumberGenerator]::Fill($random)
  [System.IO.File]::WriteAllText($tokenFile, [Convert]::ToHexString($random))
}
$token = [System.IO.File]::ReadAllText($tokenFile).Trim()
New-Item -ItemType Directory -Path $data -Force | Out-Null
$link = Join-Path $data 'models'
if (-not (Test-Path -LiteralPath $link)) {
  New-Item -ItemType Junction -Path $link -Target $models | Out-Null
}

$env:MIAOBAN_AVATAR_DATA = $data
$env:MIAOBAN_MUSETALK_MODEL_DIR = $models
$env:MIAOBAN_OPENAVATARCHAT_SRC = $source
$env:MIAOBAN_AVATAR_RUNTIME_TOKEN = $token
$env:MIAOBAN_MUSETALK_BATCH_SIZE = '2'

$ip = (& $python (Join-Path $runtime 'network.py')).Trim()
if (-not $ip) { throw '无法确定电脑的局域网 IPv4 地址' }
$config = @{
  MIAOBAN_LOCAL_AVATAR_URL = "http://${ip}:18080"
  MIAOBAN_LOCAL_AVATAR_TOKEN = $token
} | ConvertTo-Json -Compress
[System.IO.File]::WriteAllText($buildConfig, $config)
Write-Host "数字人服务地址已自动写入个人 APK 配置： http://${ip}:18080"
Write-Host '令牌已保存在本机，不会显示在终端。'
if ($NoLaunch) { return }

Push-Location $project
try {
  & $python -m backend.avatar_runtime.local_launcher
  if ($LASTEXITCODE -ne 0) { throw "数字人服务退出：$LASTEXITCODE" }
} finally {
  Pop-Location
}
