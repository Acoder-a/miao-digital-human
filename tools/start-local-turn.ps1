param([string]$Toolchain = 'E:\miaoban-toolchain')
$ErrorActionPreference = 'Stop'
$env:SystemRoot = 'C:\Windows'
$env:WINDIR = 'C:\Windows'
$secretPath = Join-Path $Toolchain 'turn-local-secret.txt'
if (-not (Test-Path -LiteralPath $secretPath)) { throw '缺少本机 TURN 凭据，请重新构建 APK。' }
$secret = (Get-Content -LiteralPath $secretPath -Raw).Trim()
if ($secret -notmatch '^[a-f0-9]{48}$') { throw '本机 TURN 凭据格式无效。' }
& wsl.exe -d Ubuntu -- systemctl is-active --quiet miaoban-turn.service
if ($LASTEXITCODE -eq 0) { exit 0 }
$ip = ((& wsl.exe -d Ubuntu -- hostname -I) -replace '\x00', '').Trim().Split(' ')[0]
if ($ip -notmatch '^\d+\.\d+\.\d+\.\d+$') { throw '无法获取 WSL 地址。' }
$config = @(
  'listening-ip=127.0.0.1', "relay-ip=$ip", 'listening-port=3478',
  'fingerprint', 'lt-cred-mech', 'realm=miaoban.local', "user=miaoban:$secret",
  'no-udp', 'no-tls', 'no-dtls', 'no-cli', 'no-multicast-peers',
  'no-loopback-peers', 'min-port=49160', 'max-port=49200', 'log-file=stdout'
) -join "`n"
$config | & wsl.exe -d Ubuntu -- bash -lc 'umask 077; cat > /root/miaoban-turn.conf'
if ($LASTEXITCODE -ne 0) { throw '无法写入本机 TURN 配置。' }
& wsl.exe -d Ubuntu -- systemd-run --unit=miaoban-turn --property=Restart=on-failure /usr/bin/turnserver -c /root/miaoban-turn.conf
if ($LASTEXITCODE -ne 0) { throw '本机 TURN 服务启动失败。' }
