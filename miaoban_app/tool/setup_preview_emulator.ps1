param([string]$Toolchain = 'E:\miaoban-toolchain')

$ErrorActionPreference = 'Stop'
$sdk = Join-Path $Toolchain 'android'
$sdkManager = Join-Path $sdk 'cmdline-tools\latest\bin\sdkmanager.bat'
$avdManager = Join-Path $sdk 'cmdline-tools\latest\bin\avdmanager.bat'
$image = 'system-images/android-35/google_apis/x86_64'
$avdName = 'Miaoban_Phone_API_35'

if (-not $env:SystemRoot) { $env:SystemRoot = 'C:\Windows' }
if (-not $env:windir) { $env:windir = $env:SystemRoot }
if (-not $env:JAVA_HOME) { $env:JAVA_HOME = 'C:\Users\Administrator\.jdks\ms-17.0.17' }
$env:ANDROID_HOME = $sdk
$env:ANDROID_SDK_ROOT = $sdk

if (-not (Test-Path -LiteralPath $sdkManager) -or
    -not (Test-Path -LiteralPath $avdManager)) {
  throw "Android SDK 命令行工具不完整：$sdk"
}

$installed = & $sdkManager --list_installed 2>&1 | Out-String
if ($installed -notmatch [regex]::Escape($image)) {
  Write-Host '正在安装 Android 35 Google APIs 模拟器镜像（约 1.6 GB，仅需一次）…'
  & $sdkManager --install $image
  if ($LASTEXITCODE -ne 0) { throw 'Android 系统镜像安装失败。' }
}

$availableAvds = & $avdManager list avd 2>&1 | Out-String
if ($availableAvds -notmatch [regex]::Escape($avdName)) {
  Write-Host "正在创建手机模拟器 $avdName …"
  'no' | & $avdManager create avd -n $avdName -k 'system-images;android-35;google_apis;x86_64' -d pixel_7
  if ($LASTEXITCODE -ne 0) { throw 'Android 手机模拟器创建失败。' }
}

Write-Host "模拟器已准备好：$avdName"
Write-Host '运行 .\tool\dev.ps1 -Action preview 启动 App 热重载预览。'
