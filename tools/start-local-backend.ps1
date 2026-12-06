# Compatibility entry point for existing shortcuts and scheduled tasks.
& (Join-Path $PSScriptRoot "..\scripts\dev\start-local-backend.ps1") @args
