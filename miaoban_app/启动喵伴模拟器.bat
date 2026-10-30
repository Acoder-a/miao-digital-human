@echo off
setlocal EnableExtensions
chcp 65001 >nul

rem Always run from this batch file's directory, even when launched by a shortcut.
set "APP_ROOT=%~dp0"
set "PREVIEW_SCRIPT=%APP_ROOT%tool\dev.ps1"
set "TOOLCHAIN=E:\miaoban-toolchain"

if not exist "%PREVIEW_SCRIPT%" (
  echo [ERROR] Preview startup script was not found:
  echo         "%PREVIEW_SCRIPT%"
  pause
  exit /b 1
)

if not exist "%TOOLCHAIN%\flutter\bin\flutter.bat" (
  echo [ERROR] Flutter toolchain was not found:
  echo         "%TOOLCHAIN%"
  echo         Please check the Toolchain path in tool\dev.ps1.
  pause
  exit /b 1
)

pushd "%APP_ROOT%"
echo [INFO] Starting Miaoban Android preview...
echo [INFO] Project : %APP_ROOT%
echo [INFO] Toolchain: %TOOLCHAIN%
echo.

powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -NoExit ^
  -File "%PREVIEW_SCRIPT%" -Action preview -Toolchain "%TOOLCHAIN%"

set "EXIT_CODE=%ERRORLEVEL%"
popd
echo.
echo Preview process exited with code %EXIT_CODE%.
pause
exit /b %EXIT_CODE%
