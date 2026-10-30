$ErrorActionPreference = 'Stop'
$project = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$launcher = Join-Path $PSScriptRoot 'start-local-avatar.ps1'
$startup = [Environment]::GetFolderPath('Startup')
if (-not $startup) { throw '无法定位当前用户的开机启动文件夹' }
$linkPath = Join-Path $startup '喵伴数字人本机服务.lnk'
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($linkPath)
$shortcut.TargetPath = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$shortcut.Arguments = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + $launcher + '"'
$shortcut.WorkingDirectory = $project
$shortcut.WindowStyle = 7
$shortcut.Description = '登录电脑后启动喵伴数字人 GPU 服务'
$shortcut.Save()
Write-Host "已设置登录电脑后自动启动喵伴数字人服务：$linkPath"
