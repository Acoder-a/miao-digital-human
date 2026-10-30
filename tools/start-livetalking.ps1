param(
    [int]$Port = 8010,
    [int]$BatchSize = 4,
    [string]$AvatarId = 'miaoban_primary',
    [ValidateSet('Start', 'Stop', 'Status')]
    [string]$Action = 'Start'
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$modelPath = Join-Path $repoRoot 'models\LiveTalk\wav2lip256.pth'
if (-not (Test-Path -LiteralPath $modelPath)) {
    throw "找不到 Wav2Lip 权重：$modelPath"
}

$env:SystemRoot = 'C:\Windows'
$env:WINDIR = 'C:\Windows'
$env:ComSpec = 'C:\Windows\System32\cmd.exe'
$env:Path = "C:\Windows\System32;C:\Windows;$env:Path"

$check = & wsl.exe -d Ubuntu -- bash -lc 'test -x "$HOME/miaoban-runtime/livetalking/.venv/bin/python" && test -d "$HOME/miaoban-runtime/livetalking/data/avatars/miaoban_primary"'
if ($LASTEXITCODE -ne 0) {
    throw 'LiveTalking 运行环境或人物缓存缺失。请先完成模型安装和视频预处理。'
}

$unit = @"
[Unit]
Description=Miaoban LiveTalking Wav2Lip avatar service
After=network.target

[Service]
Type=simple
WorkingDirectory=/root/miaoban-runtime/livetalking
Environment=PYTHONUNBUFFERED=1
ExecStart=/root/miaoban-runtime/livetalking/.venv/bin/python app.py --transport webrtc --model wav2lip --avatar_id $AvatarId --listenport $Port --batch_size $BatchSize
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
"@
$unit | & wsl.exe -d Ubuntu -- bash -lc 'cat > /etc/systemd/system/miaoban-livetalking.service'
if ($LASTEXITCODE -ne 0) { throw '无法写入 LiveTalking systemd 服务配置。' }
& wsl.exe -d Ubuntu -- systemctl daemon-reload
if ($LASTEXITCODE -ne 0) { throw 'systemd 配置刷新失败。' }

if ($Action -eq 'Stop') {
    & wsl.exe -d Ubuntu -- systemctl stop miaoban-livetalking.service
    Write-Host 'LiveTalking 已停止。'
    exit 0
}
if ($Action -eq 'Status') {
    & wsl.exe -d Ubuntu -- systemctl status miaoban-livetalking.service --no-pager
    exit $LASTEXITCODE
}

# WSL may shut down as soon as the last wsl.exe client exits, even while the
# systemd unit is running. Keep one hidden client attached for the call session.
$keepAlive = & wsl.exe -d Ubuntu -- pgrep -f '^sleep infinity$'
if ($LASTEXITCODE -ne 0 -or -not $keepAlive) {
    $client = Start-Process -FilePath 'C:\Windows\System32\wsl.exe' -ArgumentList @('-d', 'Ubuntu', '--', 'sleep', 'infinity') -WindowStyle Hidden -PassThru
    Start-Sleep -Seconds 1
    if ($client.HasExited) { throw 'WSL 后台保活进程未能启动。' }
}

& wsl.exe -d Ubuntu -- systemctl enable --now miaoban-livetalking.service
if ($LASTEXITCODE -ne 0) { throw 'LiveTalking 服务启动失败。查看：wsl -d Ubuntu -- journalctl -u miaoban-livetalking -n 60 --no-pager' }

$wslAddress = ((& wsl.exe -d Ubuntu -- hostname -I) -replace '\x00', '').Trim().Split(' ')[0]
if (-not $wslAddress) { throw '无法获取 WSL 网络地址。' }
$deadline = (Get-Date).AddSeconds(90)
do {
    Start-Sleep -Seconds 2
    $httpStatus = 0
    $statusText = & 'C:\Windows\System32\curl.exe' --silent --output NUL --write-out '%{http_code}' --noproxy '*' --max-time 3 "http://${wslAddress}:$Port/"
    if ($statusText -match '^\d{3}$') { $httpStatus = [int]$statusText }
    if ($httpStatus -ge 200 -and $httpStatus -lt 400) {
        Write-Host "LiveTalking 已就绪：http://${wslAddress}:$Port/"
        Write-Host "模型：Wav2Lip 256 · 人物：$AvatarId · batch=$BatchSize"
        Write-Host "运行日志：WSL ~/miaoban-runtime/livetalking/livetalking.log"
        exit 0
    }
    $state = & wsl.exe -d Ubuntu -- systemctl is-active miaoban-livetalking.service
    if ($LASTEXITCODE -ne 0 -or $state -ne 'active') {
        $log = & wsl.exe -d Ubuntu -- journalctl -u miaoban-livetalking.service -n 50 --no-pager
        throw "LiveTalking 启动失败。最近日志：`n$($log -join "`n")"
    }
} while ((Get-Date) -lt $deadline)

throw "LiveTalking 启动超时；查看 WSL 日志 ~/miaoban-runtime/livetalking/livetalking.log"
