# Registers the Miaoban main backend (port 8000) to start hidden at logon.
# Mirrors tools/enable-local-avatar-autostart.ps1. ASCII-only on purpose so
# Windows PowerShell 5.1 reads this file correctly without a BOM; all paths
# that contain non-ASCII characters are derived at runtime from $PSScriptRoot.
$ErrorActionPreference = 'Stop'
if (-not $env:SystemRoot) { $env:SystemRoot = 'C:\Windows' }
$project = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$python = 'E:\python3.12\python.exe'
$server = Join-Path $project 'backend\run_server.py'
$workdir = Join-Path $project 'backend'
if (-not (Test-Path -LiteralPath $python)) { throw "python not found: $python" }
if (-not (Test-Path -LiteralPath $server)) { throw "run_server.py not found: $server" }

$startup = [Environment]::GetFolderPath('Startup')
if (-not $startup) { throw 'cannot locate the per-user Startup folder' }
$linkPath = Join-Path $startup 'Miaoban-Backend-8000.lnk'
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($linkPath)
$shortcut.TargetPath = $python
$shortcut.Arguments = '"' + $server + '"'
$shortcut.WorkingDirectory = $workdir
$shortcut.WindowStyle = 7
$shortcut.Description = 'Start the Miaoban backend API (port 8000) hidden at logon'
$shortcut.Save()
Write-Host "Startup shortcut created: $linkPath"
