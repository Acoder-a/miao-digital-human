param([switch]$Worker)
$ErrorActionPreference = 'Stop'
$env:SystemRoot = 'C:\Windows'
$env:WINDIR = 'C:\Windows'
$env:ComSpec = 'C:\Windows\System32\cmd.exe'
[Environment]::SetEnvironmentVariable('ProgramFiles(x86)', 'C:\Program Files (x86)', 'Process')
$python = 'E:\miaoban-toolchain\venv-train\Scripts\python.exe'
$analyzer = Join-Path $PSScriptRoot 'prepare-livetalking-idle.py'
$avatars = '\\wsl.localhost\Ubuntu\root\miaoban-runtime\livetalking\data\avatars'
$workerLog = 'E:\miaoban-toolchain\idle-worker.log'
if (-not (Test-Path -LiteralPath $python) -or -not (Test-Path -LiteralPath $analyzer)) {
    throw 'Idle motion analysis tools are missing.'
}
if (-not $Worker) {
    Start-Process -FilePath 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -ArgumentList @('-NoProfile','-ExecutionPolicy','Bypass','-File', ('"' + $PSCommandPath + '"'), '-Worker') -WindowStyle Hidden | Out-Null
    exit 0
}
$created = $false
$mutex = New-Object System.Threading.Mutex($true, 'Local\MiaobanLiveTalkingIdleWorker', [ref]$created)
if (-not $created) { $mutex.Dispose(); exit 0 }
try {
    Add-Content -LiteralPath $workerLog -Value "$(Get-Date -Format s) idle worker started"
    while ($true) {
        try {
            $sessions = Invoke-RestMethod -Uri 'http://127.0.0.1:8010/api/admin/sessions' -TimeoutSec 5
            $tasks = Invoke-RestMethod -Uri 'http://127.0.0.1:8010/api/avatar/tasks' -TimeoutSec 5
            if ($sessions.code -ne 0 -or $tasks.code -ne 0 -or @($sessions.data.sessions).Count -gt 0) {
                Start-Sleep -Seconds 10
                continue
            }
            $busy = @($tasks.data.tasks | Where-Object { $_.status -in @('pending','running') } | ForEach-Object { $_.avatar_id })
            if ($busy.Count -gt 0) {
                Start-Sleep -Seconds 10
                continue
            }
            foreach ($dir in (Get-ChildItem -LiteralPath $avatars -Directory -ErrorAction SilentlyContinue)) {
                if ($dir.Name -eq 'miaoban_primary' -or $dir.Name -notmatch '^miaoban_[A-Za-z0-9_-]{1,80}$' -or $dir.Name -in $busy) { continue }
                $coords = Join-Path $dir.FullName 'coords.pkl'
                $idle = Join-Path $dir.FullName 'idle_frames.json'
                if (-not (Test-Path -LiteralPath $coords)) { continue }
                if (Test-Path -LiteralPath $idle) {
                    try {
                        $meta = Get-Content -LiteralPath $idle -Raw | ConvertFrom-Json
                        if ($meta.version -ge 2 -and (Get-Item -LiteralPath $idle).LastWriteTimeUtc -ge (Get-Item -LiteralPath $coords).LastWriteTimeUtc) { continue }
                    } catch { }
                }
                Add-Content -LiteralPath $workerLog -Value "$(Get-Date -Format s) analyzing a prepared avatar"
                $ErrorActionPreference = 'Continue'
                & $python $analyzer $dir.FullName *> $null
                $result = $LASTEXITCODE
                $ErrorActionPreference = 'Stop'
                Add-Content -LiteralPath $workerLog -Value "$(Get-Date -Format s) analysis exit=$result"
                break
            }
        } catch {
            $ErrorActionPreference = 'Stop'
            Add-Content -LiteralPath $workerLog -Value "$(Get-Date -Format s) worker error: $($_.Exception.Message)"
        }
        Start-Sleep -Seconds 15
    }
} finally {
    $mutex.ReleaseMutex()
    $mutex.Dispose()
}
