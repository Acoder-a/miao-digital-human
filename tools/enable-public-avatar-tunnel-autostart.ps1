param(
    [string]$Server = '47.93.229.148'
)

$ErrorActionPreference = 'Stop'
$launcher = Join-Path $PSScriptRoot 'start-public-avatar-tunnel.ps1'
if (-not (Test-Path -LiteralPath $launcher)) {
    throw "Tunnel launcher was not found: $launcher"
}

$startup = [Environment]::GetFolderPath('Startup')
$commandFile = Join-Path $startup 'Miaoban Public Avatar Tunnel.cmd'
$content = @"
@echo off
start "" /min powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "$launcher" -Server "$Server"
"@
[System.IO.File]::WriteAllText($commandFile, $content, [System.Text.UTF8Encoding]::new($false))
Write-Host "Created startup launcher: $commandFile"
