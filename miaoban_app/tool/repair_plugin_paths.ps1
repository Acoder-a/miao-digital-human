param([Parameter(Mandatory=$true)][string]$ProjectPath)
$ErrorActionPreference = 'Stop'
$metadata = Join-Path $ProjectPath '.flutter-plugins-dependencies'
if (-not (Test-Path -LiteralPath $metadata)) { throw "Flutter 插件清单不存在：$metadata" }
$json = Get-Content -LiteralPath $metadata -Raw | ConvertFrom-Json
$fixed = 0
foreach ($platform in @('android','ios','linux','macos','windows','web')) {
  foreach ($plugin in $json.plugins.$platform) {
    if ($plugin.path -is [string]) {
      $path = [regex]::Replace($plugin.path, '\\{2,}', '\')
      if ($path -ne $plugin.path) { $fixed++; $plugin.path = $path }
    }
  }
}
if ($fixed -gt 0) {
  $normalized = $json | ConvertTo-Json -Depth 60 -Compress
  [System.IO.File]::WriteAllText($metadata, $normalized, [System.Text.UTF8Encoding]::new($false))
  Write-Host "已修正 Flutter Windows 插件清单中的 $fixed 条重复路径。"
}

# flutter_webrtc 0.12.x 的 Android 子工程固定 compileSdk 31，但其
# androidx 传递依赖要求至少 34。仅设置 App 的 compileSdk 不会传给该子工程，
# 因而在本地依赖缓存的插件脚本中把它提升到项目当前使用的 API 36。
$webrtc = $json.plugins.android | Where-Object { $_.name -eq 'flutter_webrtc' } | Select-Object -First 1
if ($webrtc -and $webrtc.path) {
  $webrtcGradle = Join-Path $webrtc.path 'android\build.gradle'
  if (Test-Path -LiteralPath $webrtcGradle) {
    $gradleText = Get-Content -LiteralPath $webrtcGradle -Raw
    if ($gradleText -match '(?m)^\s*compileSdkVersion\s+31\s*$') {
      $gradleText = [regex]::Replace($gradleText, '(?m)^\s*compileSdkVersion\s+31\s*$', '    compileSdkVersion 36')
      [System.IO.File]::WriteAllText($webrtcGradle, $gradleText, [System.Text.UTF8Encoding]::new($false))
      Write-Host '已将 flutter_webrtc Android 插件 compileSdk 从 31 调整到 36，满足 AndroidX 依赖元数据要求。'
    }
  }
}
