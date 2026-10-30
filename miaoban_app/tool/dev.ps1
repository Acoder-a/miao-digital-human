param(
  [ValidateSet('doctor','analyze','test','build','run','setup-preview','preview','acceptance','ai-check')]
  [string]$Action = 'run',
  [string]$Device = '',
  [string]$ApiUrl = 'https://47.93.229.148',
  [string]$AvatarConfigPath = '',
  [ValidateSet('','musetalk','flashhead')]
  [string]$AvatarEngine = '',
  [switch]$PreferHostedAvatar,
  [string]$LiveTalkingUrl = '',
  [string]$Toolchain = 'E:\miaoban-toolchain'
)
$ErrorActionPreference = 'Stop'
# PowerShell 7 可把原生程序写入 stderr 的普通状态行升级成 terminating
# NativeCommandError。adb 启动 daemon 时会在 stderr 输出正常提示，关闭此升级
# 行为后仍使用 $LASTEXITCODE 判断实际失败，避免脚本在模拟器启动前退出。
if (Test-Path variable:PSNativeCommandUseErrorActionPreference) {
  $PSNativeCommandUseErrorActionPreference = $false
}
# Codex 子进程可能缺少 Winsock、Node 和 Java 所需的 Windows 环境变量。
# 这些设置仅作用于当前构建进程，不修改系统全局配置。
if (-not $env:SystemRoot) { $env:SystemRoot = 'C:\Windows' }
if (-not $env:windir) { $env:windir = $env:SystemRoot }
if (-not $env:ComSpec) { $env:ComSpec = Join-Path $env:SystemRoot 'System32\cmd.exe' }
if (-not $env:LOCALAPPDATA) { $env:LOCALAPPDATA = Join-Path $env:USERPROFILE 'AppData\Local' }
if (-not $env:APPDATA) { $env:APPDATA = Join-Path $env:USERPROFILE 'AppData\Roaming' }
[Environment]::SetEnvironmentVariable('ProgramFiles(x86)', 'C:\Program Files (x86)', 'Process')
if (-not $env:PUB_CACHE) { $env:PUB_CACHE = Join-Path $env:LOCALAPPDATA 'Pub\Cache' }
$flutter = Join-Path $Toolchain 'flutter\bin\flutter.bat'
if (-not (Test-Path -LiteralPath $flutter)) { throw "Flutter not found at $flutter. Set -Toolchain to your installation." }
$env:JAVA_HOME = 'C:\Users\Administrator\.jdks\ms-17.0.17'
$env:ANDROID_HOME = Join-Path $Toolchain 'android'
$taskTemp = Join-Path $Toolchain 'tmp'
New-Item -ItemType Directory -Path $taskTemp -Force | Out-Null
$env:TEMP = $taskTemp
$env:TMP = $taskTemp
$env:JAVA_TOOL_OPTIONS = "-Djdk.net.unixdomain.tmpdir=$taskTemp -Djava.io.tmpdir=$taskTemp"
$project = Split-Path $PSScriptRoot -Parent
# 使用 ASCII 路径的目录联接，绕开 Flutter 分析器在 Windows 上的 Unicode 路径问题。
$alias = Join-Path $Toolchain 'app'
if (-not (Test-Path -LiteralPath $alias)) { New-Item -ItemType Junction -Path $alias -Target $project | Out-Null }
Push-Location $alias
try {
  switch ($Action) {
    'doctor' { & $env:ComSpec /d /c "`"$flutter`" doctor -v" }
    'analyze' { & $env:ComSpec /d /c "`"$flutter`" analyze" }
    'test' { & $env:ComSpec /d /c "`"$flutter`" test --reporter expanded" }
    'build' {
      & $flutter pub get
      if ($LASTEXITCODE -ne 0) { throw "Flutter pub get exited with $LASTEXITCODE" }
      & (Join-Path $PSScriptRoot 'repair_plugin_paths.ps1') -ProjectPath $alias
      $configCopy = $null
      try {
        if ($AvatarConfigPath) {
          if (-not (Test-Path -LiteralPath $AvatarConfigPath)) { throw "数字人构建配置不存在：$AvatarConfigPath" }
          # Flutter 从纯 ASCII 路径读取个人配置，构建后清理临时副本。
          $configCopy = Join-Path $taskTemp ("miaoban-avatar-" + [guid]::NewGuid().ToString('N') + '.json')
          Copy-Item -LiteralPath $AvatarConfigPath -Destination $configCopy
        }
        $avatarArg = if ($configCopy) { " --dart-define-from-file=`"$configCopy`"" } else { '' }
        $engineArg = if ($AvatarEngine) { " --dart-define=MIAOBAN_DEFAULT_AVATAR_ENGINE=$AvatarEngine" } else { '' }
        $hostedAvatarArg = if ($PreferHostedAvatar) { ' --dart-define=MIAOBAN_PREFER_HOSTED_AVATAR=true' } else { '' }
        $liveTalkingArg = if ($LiveTalkingUrl) { " --dart-define=MIAOBAN_LIVETALKING_URL=$LiveTalkingUrl" } else { '' }
        & $env:ComSpec /d /c "`"$flutter`" build apk --no-pub --debug --target-platform android-arm64 --dart-define=MIAOBAN_API_URL=$ApiUrl$avatarArg$engineArg$hostedAvatarArg$liveTalkingArg"
      } finally {
        if ($configCopy -and (Test-Path -LiteralPath $configCopy)) {
          Remove-Item -LiteralPath $configCopy
        }
      }
    }
    'run' { if ($Device) { & $flutter run --no-pub -d $Device "--dart-define=MIAOBAN_API_URL=$ApiUrl" } else { & $flutter run --no-pub "--dart-define=MIAOBAN_API_URL=$ApiUrl" } }
    'setup-preview' { & (Join-Path $PSScriptRoot 'setup_preview_emulator.ps1') -Toolchain $Toolchain }
    'preview' {
      & $flutter pub get
      if ($LASTEXITCODE -ne 0) { throw "Flutter pub get exited with $LASTEXITCODE" }
      & (Join-Path $PSScriptRoot 'repair_plugin_paths.ps1') -ProjectPath $alias
      $adb = Join-Path $Toolchain 'android\platform-tools\adb.exe'
      $emulator = Join-Path $Toolchain 'android\emulator\emulator.exe'
      $avdName = 'Miaoban_Phone_API_35'
      # 开启 AVD 的实体键盘映射，方便在电脑上直接输入手机号和文本。
      $avdConfig = Join-Path $env:USERPROFILE ".android\avd\$avdName.avd\config.ini"
      if (Test-Path -LiteralPath $avdConfig) {
        $avdSettings = Get-Content -LiteralPath $avdConfig -Raw
        if ($avdSettings -match '(?m)^hw\.keyboard=') {
          $avdSettings = [regex]::Replace($avdSettings, '(?m)^hw\.keyboard=.*$', 'hw.keyboard=yes')
        } else {
          $avdSettings += "`r`nhw.keyboard=yes`r`n"
        }
        Set-Content -LiteralPath $avdConfig -Value $avdSettings -NoNewline
      }
      if (-not (Test-Path -LiteralPath $emulator)) {
        throw 'Android Emulator 尚未安装。先按 docs/desktop-preview.md 执行一次模拟器准备步骤。'
      }
      # A previously interrupted Flutter/emulator session can leave adb.exe
      # running without a listener on port 5037. Recover that stale daemon so
      # Flutter does not lose the device immediately after installing the APK.
      & $adb start-server 2>&1 | Out-Null
      if ($LASTEXITCODE -ne 0) {
        Get-Process adb -ErrorAction SilentlyContinue |
          Where-Object { $_.Path -eq $adb } |
          Stop-Process -Force
        Start-Sleep -Milliseconds 500
        & $adb start-server 2>&1 | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'ADB 服务启动失败，请关闭其他 Android 调试工具后重试。' }
      }
      $serial = $null
      $devices = & $adb devices
      foreach ($line in $devices) {
        if ($line -match '^(emulator-\d+)\s+device$') { $serial = $Matches[1]; break }
      }
      if (-not $serial) {
        Start-Process -FilePath $emulator -ArgumentList @('-avd', $avdName) -WindowStyle Normal | Out-Null
        for ($i = 0; $i -lt 120 -and -not $serial; $i++) {
          Start-Sleep -Seconds 1
          $devices = & $adb devices
          foreach ($line in $devices) {
            if ($line -match '^(emulator-\d+)\s+device$') { $serial = $Matches[1]; break }
          }
        }
      }
      if (-not $serial) { throw '模拟器启动超时，请先手动打开 Android Emulator 后重试。' }
      $booted = $false
      for ($i = 0; $i -lt 120; $i++) {
        if ((& $adb -s $serial shell getprop sys.boot_completed 2>$null) -match '1') {
          $booted = $true
          break
        }
        Start-Sleep -Seconds 1
      }
      if (-not $booted) { throw 'Android 模拟器未能在两分钟内启动完成。' }
      & $flutter run --no-pub -d $serial "--dart-define=MIAOBAN_API_URL=$ApiUrl"
    }
    'acceptance' {
      if (-not $Device) { throw 'Pass -Device with a physical Android serial from adb devices.' }
      & $flutter test integration_test/device_acceptance_test.dart -d $Device --no-uninstall --reporter expanded
    }
    'ai-check' {
      if (-not $Device) { throw 'Pass -Device with a physical Android serial from adb devices.' }
      & $flutter test integration_test/ai_connection_test.dart -d $Device --no-uninstall --reporter expanded
    }
  }
  if ($LASTEXITCODE -ne 0) { throw "Flutter exited with $LASTEXITCODE" }
} finally { Pop-Location }
