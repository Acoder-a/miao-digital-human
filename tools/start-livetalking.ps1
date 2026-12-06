param(
    [ValidateRange(1024, 65535)]
    [int]$Port = 8010,
    [ValidateRange(1, 8)]
    [int]$BatchSize = 4,
    [string]$AvatarId = 'miaoban_primary',
    [ValidateSet('Start', 'Stop', 'Status')]
    [string]$Action = 'Start'
)

# Compatibility entry point for existing shortcuts and scheduled tasks.
& (Join-Path $PSScriptRoot "..\scripts\livetalking\start-livetalking.ps1") @PSBoundParameters
