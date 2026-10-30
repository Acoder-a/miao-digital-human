param([string]$HostAddress = '0.0.0.0', [int]$Port = 8000)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$settingsPath = Join-Path $PSScriptRoot '.env'
if (-not (Test-Path -LiteralPath $settingsPath)) {
  throw 'Create backend/.env from .env.example and set QNAI_API_KEY and MIAOBAN_APP_TOKEN.'
}
foreach ($line in Get-Content -LiteralPath $settingsPath) {
  if ($line -match '^\s*(#|$)') { continue }
  $parts = $line.Split('=', 2)
  if ($parts.Count -ne 2 -or $parts[0] -notmatch '^[A-Z_]+$') { continue }
  [Environment]::SetEnvironmentVariable($parts[0], $parts[1], 'Process')
}
if (-not $env:QNAI_API_KEY) { throw 'QNAI_API_KEY is empty.' }
if (-not $env:DASHSCOPE_API_KEY) { throw 'DASHSCOPE_API_KEY is empty.' }
if (-not $env:MIAOBAN_APP_TOKEN) { throw 'MIAOBAN_APP_TOKEN is empty.' }
python -m uvicorn miaoban.api:app --host $HostAddress --port $Port
