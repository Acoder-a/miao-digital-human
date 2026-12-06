param(
    [ValidateRange(1024, 65535)]
    [int]$Port = 8010,
    [ValidateRange(1, 8)]
    [int]$BatchSize = 4,
    [string]$AvatarId = 'miaoban_primary',
    [ValidateSet('Start', 'Stop', 'Status')]
    [string]$Action = 'Start'
)

$ErrorActionPreference = 'Stop'
$env:SystemRoot = 'C:\Windows'
$env:WINDIR = 'C:\Windows'
$env:ComSpec = 'C:\Windows\System32\cmd.exe'
$env:Path = "C:\Windows\System32;C:\Windows;$env:Path"

if ($Action -eq 'Stop') {
    & wsl.exe -d Ubuntu -- systemctl stop miaoban-livetalking.service
    Write-Host 'LiveTalking 已停止。'
    exit $LASTEXITCODE
}
if ($Action -eq 'Status') {
    & wsl.exe -d Ubuntu -- systemctl status miaoban-livetalking.service --no-pager
    exit $LASTEXITCODE
}

if ($AvatarId -notmatch '^[A-Za-z0-9_-]{1,80}$') {
    throw 'AvatarId 只能包含英文字母、数字、下划线和连字符。'
}
$existing = & 'C:\Windows\System32\curl.exe' --silent --noproxy '*' --max-time 3 "http://127.0.0.1:$Port/api/avatar/tasks"
if ($LASTEXITCODE -eq 0) {
    try {
        $health = $existing | ConvertFrom-Json
        if ($health.code -eq 0 -and $null -ne $health.data.tasks) {
            # A running systemd unit does not keep WSL alive after the last client exits.
            $keepAlive = & wsl.exe -d Ubuntu -- pgrep -f '^sleep infinity$'
            if ($LASTEXITCODE -ne 0 -or -not $keepAlive) {
                Start-Process -FilePath 'C:\Windows\System32\wsl.exe' -ArgumentList @('-d', 'Ubuntu', '--', 'sleep', 'infinity') -WindowStyle Hidden | Out-Null
            }
            Write-Host "LiveTalking 已在 http://127.0.0.1:$Port/ 运行。"
            exit 0
        }
    } catch { }
}
$preflight = @"
set -e
cd `"`$HOME/miaoban-runtime/livetalking`"
test -x .venv/bin/python
test -f models/wav2lip.pth
test -d `"data/avatars/$AvatarId`"
command -v ffmpeg >/dev/null
.venv/bin/python -c 'import torch; assert torch.cuda.is_available(), "CUDA is unavailable"; print("CUDA:", torch.cuda.get_device_name(0))'
.venv/bin/python -c 'import socket, sys; s=socket.socket(); s.bind(("0.0.0.0", int(sys.argv[1]))); s.close()' $Port
"@
& wsl.exe -d Ubuntu -- bash -lc $preflight
if ($LASTEXITCODE -ne 0) {
    throw 'LiveTalking 检查失败：需要可用的 WSL CUDA、FFmpeg、Wav2Lip 权重和指定 Avatar 缓存。'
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
        # The phone uses adb reverse to reach the Windows loopback address.
        # A healthy WSL address alone is insufficient when WSL localhost
        # forwarding is unavailable.
        $loopbackStatus = & 'C:\Windows\System32\curl.exe' --silent --output NUL --write-out '%{http_code}' --noproxy '*' --max-time 3 "http://127.0.0.1:$Port/"
        if ($loopbackStatus -notmatch '^[23]\d{2}$') {
            throw "LiveTalking 在 WSL 内已启动，但 Windows 无法访问 http://127.0.0.1:$Port/。请检查 WSL localhost 转发；手机的 adb reverse 依赖此地址。"
        }
        Write-Host "LiveTalking 已就绪：http://${wslAddress}:$Port/"
        Write-Host "Windows/手机 USB 入口：http://127.0.0.1:$Port/"
        Write-Host "模型：Wav2Lip 256 · 人物：$AvatarId · batch=$BatchSize"
        Write-Host '访问范围：本机/局域网实验环境；不要将 8010 端口直接公开到公网。'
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
