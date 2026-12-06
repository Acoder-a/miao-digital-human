param([string]$Toolchain = 'E:\miaoban-toolchain')

# Compatibility entry point for existing shortcuts and scheduled tasks.
& (Join-Path $PSScriptRoot "..\scripts\dev\start-local-turn.ps1") @PSBoundParameters
