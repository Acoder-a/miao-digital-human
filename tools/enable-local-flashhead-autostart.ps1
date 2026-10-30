$ErrorActionPreference = 'Stop'
$project = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$launcher = Join-Path $PSScriptRoot 'start-local-flashhead.ps1'
$startup = [Environment]::GetFolderPath('Startup')
if (-not $startup) { throw 'Startup folder is unavailable' }
$shortcutPath = Join-Path $startup 'Miaoban FlashHead Trial.lnk'
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$shortcut.Arguments = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + $launcher + '"'
$shortcut.WorkingDirectory = $project
$shortcut.WindowStyle = 7
$shortcut.Description = 'Start local MiaoBan FlashHead trial service after login'
$shortcut.Save()
Write-Output $shortcutPath
