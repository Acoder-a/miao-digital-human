param([switch]$Worker)

# Compatibility entry point for existing shortcuts and scheduled tasks.
& (Join-Path $PSScriptRoot "..\scripts\livetalking\start-idle-worker.ps1") @PSBoundParameters
