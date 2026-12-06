# 喵伴个人电脑后端：语音、聊天、人物档案和 Agent 在本机运行。
$ErrorActionPreference = 'Stop'
if (-not $env:SystemRoot) { $env:SystemRoot = 'C:\Windows' }
if (-not $env:windir) { $env:windir = $env:SystemRoot }
if (-not $env:ComSpec) { $env:ComSpec = Join-Path $env:SystemRoot 'System32\cmd.exe' }
$project = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$python = 'E:\python3.12\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw '缺少本机 Python 3.12' }

$client = New-Object System.Net.Sockets.TcpClient
try {
  $connect = $client.BeginConnect('127.0.0.1', 8001, $null, $null)
  if ($connect.AsyncWaitHandle.WaitOne(250)) {
    try { $client.EndConnect($connect); return } catch { }
  }
} finally { $client.Dispose() }

Push-Location (Join-Path $project 'backend')
try {
  $env:MIAOBAN_BIND_PORT = '8001'
  $env:MIAOBAN_PORT = '8001'
  & $python (Join-Path $project 'backend\run_server.py')
  if ($LASTEXITCODE -ne 0) { throw "喵伴本机后端退出：$LASTEXITCODE" }
} finally { Pop-Location }
