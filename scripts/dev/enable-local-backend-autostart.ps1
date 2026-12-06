# 登录电脑后自动启动个人后端；窗口隐藏，日志由启动进程保存。
$ErrorActionPreference = 'Stop'
if (-not $env:SystemRoot) { $env:SystemRoot = 'C:\Windows' }
$project = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$startup = [Environment]::GetFolderPath('Startup')
if (-not $startup) { throw '无法定位当前用户的开机启动文件夹' }
$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut(
  (Join-Path $startup '喵伴本机后端.lnk'))
$shortcut.TargetPath = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$shortcut.Arguments = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' +
  (Join-Path $PSScriptRoot 'start-local-backend.ps1') + '"'
$shortcut.WorkingDirectory = $project
$shortcut.WindowStyle = 7
$shortcut.Description = '登录后启动喵伴个人电脑后端'
$shortcut.Save()
Write-Host '已设置喵伴本机后端开机自启。'
