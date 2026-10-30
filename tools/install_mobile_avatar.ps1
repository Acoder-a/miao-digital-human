param(
    [Parameter(Mandatory=$true)][string]$ProfileId,
    [Parameter(Mandatory=$true)][string]$AvatarPackage,
    [Parameter(Mandatory=$true)][string]$PayloadDirectory,
    [string]$Serial = ''
)
$ErrorActionPreference = 'Stop'
if ($ProfileId -notmatch '^[A-Za-z0-9_-]{1,128}$') { throw '人物编号格式无效。' }
$adb = 'E:\miaoban-toolchain\android\platform-tools\adb.exe'
if (-not (Test-Path -LiteralPath $adb)) { throw '找不到 adb，请先安装 Android 工具链。' }
$avatar = (Resolve-Path -LiteralPath $AvatarPackage).Path
$payload = (Resolve-Path -LiteralPath $PayloadDirectory).Path
if (-not (Test-Path -LiteralPath (Join-Path $avatar 'avatar.json'))) { throw '人物包缺少 avatar.json。' }
if (-not (Test-Path -LiteralPath (Join-Path $payload 'phone_config.json'))) { throw '模型包缺少 phone_config.json。' }
if (-not (Test-Path -LiteralPath (Join-Path $payload 'generator.onnx')) -and
    -not (Get-ChildItem -LiteralPath $payload -Filter '*.onnx' -File -Recurse | Select-Object -First 1)) {
    throw '模型包中找不到推理图，请确认采用 NanoAvatar Android QNN 模型目录。'
}
$args = @()
if ($Serial) { $args += @('-s', $Serial) }
$devices = & $adb @args devices -l
if ($LASTEXITCODE -ne 0) { throw 'adb 无法读取设备。' }
$usable = @($devices | Where-Object { $_ -match '\sdevice\s' })
if ($usable.Count -ne 1 -and -not $Serial) { throw '请连接一台开启 USB 调试的实体手机，或使用 -Serial 指定设备。' }
$device = if ($Serial) { @('-s', $Serial) } else { @() }
$abi = & $adb @device shell getprop ro.product.cpu.abi
$sdk = & $adb @device shell getprop ro.build.version.sdk
if ($abi.Trim() -ne 'arm64-v8a') { throw "数字人需要 ARM64 安卓手机；当前设备 ABI：$abi" }
if ([int]$sdk.Trim() -lt 31) { throw "数字人需 Android 12 或更新版本；当前 API：$sdk" }
$root = '/sdcard/Android/data/cn.miaoban.miaoban_app/files/digital_human'
& $adb @device shell mkdir -p "$root/avatars/$ProfileId" "$root/payload"
if ($LASTEXITCODE -ne 0) { throw '无法创建应用专属目录，请先安装并打开喵伴。' }
& $adb @device push "$avatar/." "$root/avatars/$ProfileId/"
if ($LASTEXITCODE -ne 0) { throw '复制人物包失败。' }
& $adb @device push "$payload/." "$root/payload/"
if ($LASTEXITCODE -ne 0) { throw '复制推理模型失败。' }
Write-Output "人物和模型已写入设备 $($Serial) 的应用数据目录；首次推理需等待 NPU 初始化。"
