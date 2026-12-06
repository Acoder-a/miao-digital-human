@echo off
setlocal EnableExtensions
set "SystemRoot=C:\Windows"
set "WINDIR=C:\Windows"
set "ComSpec=C:\Windows\System32\cmd.exe"
set "PATH=C:\Windows\System32;C:\Windows;%PATH%"
set "PROJECT=%~dp0"
if "%PROJECT:~-1%"=="\" set "PROJECT=%PROJECT:~0,-1%"
set "ADB=E:\miaoban-toolchain\android\platform-tools\adb.exe"
set "ADB_PORT=17037"
set "APK=%PROJECT%\dist\miaoban-1.0.15-livetalking-debug.apk"
set "RUNLOG=%PROJECT%\dist\start-phone-1.0.15.log"

if not exist "%PROJECT%\dist" mkdir "%PROJECT%\dist"
title Miaoban Avatar USB Setup
echo Miaoban startup began at %date% %time% > "%RUNLOG%"

if exist "%APK%" if exist "%PROJECT%\dist\build-1.0.15.done" goto :apk_ready
echo [1/6] Building Miaoban 1.0.15...
call "%PROJECT%\scripts\dev\build-livetalking-apk-1.0.15.bat"
if errorlevel 1 (
  echo Build failed. See: "%PROJECT%\dist\build-1.0.15.log"
  echo Build failed >> "%RUNLOG%"
  goto :failed
)

:apk_ready
echo [2/6] Starting LiveTalking GPU service...
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%PROJECT%\scripts\livetalking\start-livetalking.ps1" -Action Start >> "%RUNLOG%" 2>&1
if errorlevel 1 goto :failed

echo Starting idle motion preparation...
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%PROJECT%\scripts\livetalking\start-idle-worker.ps1" >> "%RUNLOG%" 2>&1
if errorlevel 1 goto :failed

echo Starting local WebRTC relay...
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%PROJECT%\scripts\dev\start-local-turn.ps1" >> "%RUNLOG%" 2>&1
if errorlevel 1 goto :failed

echo [3/6] Starting ADB...
"%ADB%" -P %ADB_PORT% kill-server >nul 2>&1
"%ADB%" -P %ADB_PORT% start-server >> "%RUNLOG%" 2>&1
if errorlevel 1 goto :failed

echo [4/6] Waiting for the Android phone...
echo Accept the USB debugging prompt on the phone if it appears.
"%ADB%" -P %ADB_PORT% wait-for-device >> "%RUNLOG%" 2>&1
if errorlevel 1 goto :failed

echo [5/6] Creating the USB service tunnel...
"%ADB%" -P %ADB_PORT% reverse tcp:8010 tcp:8010 >> "%RUNLOG%" 2>&1
if errorlevel 1 goto :failed
"%ADB%" -P %ADB_PORT% reverse tcp:3478 tcp:3478 >> "%RUNLOG%" 2>&1
if errorlevel 1 goto :failed
"%ADB%" -P %ADB_PORT% reverse --list | findstr /C:"tcp:8010 tcp:8010" >nul
if errorlevel 1 (
  echo ADB reverse for port 8010 was not established. >> "%RUNLOG%"
  goto :failed
)
"%ADB%" -P %ADB_PORT% reverse --list | findstr /C:"tcp:3478 tcp:3478" >nul
if errorlevel 1 (
  echo ADB reverse for port 3478 was not established. >> "%RUNLOG%"
  goto :failed
)

echo [6/6] Installing Miaoban 1.0.15 while preserving app data...
"%ADB%" -P %ADB_PORT% install -r "%APK%" >> "%RUNLOG%" 2>&1
if errorlevel 1 goto :failed
"%ADB%" -P %ADB_PORT% shell am start -n cn.miaoban.miaoban_app/.MainActivity >> "%RUNLOG%" 2>&1

echo.
echo SUCCESS. Reopen Miaoban on the phone and place a new avatar call.
echo Keep this window open while testing.
"%ADB%" -P %ADB_PORT% reverse --list
echo Success >> "%RUNLOG%"
echo LiveTalking will stay online while this window is open.
echo Press Ctrl+C or close this window to stop the local session.
"C:\Windows\System32\wsl.exe" -d Ubuntu -- sleep infinity
goto :hold

:failed
echo.
echo FAILED. Details were saved to:
echo "%RUNLOG%"
echo Keep this window open and send a screenshot of the error.

:hold
echo.
pause
exit /b
