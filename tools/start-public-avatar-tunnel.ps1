param(
    [string]$Server = '47.93.229.148',
    [string]$User = 'root',
    [int]$RemotePort = 18082,
    [int]$LocalPort = 18081,
    [string]$IdentityFile = 'C:\Users\Administrator\.ssh\id_ed25519_aliyun_47_93_229_148',
    [int]$RestartDelaySeconds = 5,
    [switch]$Once
)

$ErrorActionPreference = 'Stop'
$ssh = 'C:\Program Files\Git\usr\bin\ssh.exe'
if (-not (Test-Path -LiteralPath $ssh)) {
    $ssh = 'C:\Windows\System32\OpenSSH\ssh.exe'
}
if (-not (Test-Path -LiteralPath $ssh)) {
    throw 'OpenSSH client was not found.'
}
if (-not (Test-Path -LiteralPath $IdentityFile)) {
    throw "SSH identity file was not found: $IdentityFile"
}

$projectRoot = Split-Path -Parent $PSScriptRoot
$logDirectory = Join-Path $projectRoot 'storage\logs'
New-Item -ItemType Directory -Force -Path $logDirectory | Out-Null
$logFile = Join-Path $logDirectory 'public-avatar-tunnel.log'

$arguments = @(
    '-N', '-T',
    '-i', $IdentityFile,
    '-R', "127.0.0.1:${RemotePort}:127.0.0.1:${LocalPort}",
    '-o', 'BatchMode=yes',
    '-o', 'ExitOnForwardFailure=yes',
    '-o', 'ServerAliveInterval=30',
    '-o', 'ServerAliveCountMax=3',
    '-o', 'TCPKeepAlive=yes',
    '-o', 'ConnectTimeout=10',
    "${User}@${Server}"
)

do {
    $started = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
    Add-Content -LiteralPath $logFile -Value "[$started] starting reverse tunnel remote=$RemotePort local=$LocalPort"
    & $ssh @arguments 2>> $logFile
    $exitCode = $LASTEXITCODE
    $stopped = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
    Add-Content -LiteralPath $logFile -Value "[$stopped] tunnel stopped exit=$exitCode"
    if (-not $Once) {
        Start-Sleep -Seconds $RestartDelaySeconds
    }
} while (-not $Once)

exit $exitCode
