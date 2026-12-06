@echo off
setlocal EnableExtensions
set "SystemRoot=C:\Windows"
set "WINDIR=C:\Windows"
set "ComSpec=C:\Windows\System32\cmd.exe"
set "LOCALAPPDATA=C:\Users\Administrator\AppData\Local"
set "APPDATA=C:\Users\Administrator\AppData\Roaming"
set "USERPROFILE=C:\Users\Administrator"
set "PUB_CACHE=C:\Users\Administrator\AppData\Local\Pub\Cache"
set "ANDROID_HOME=E:\miaoban-toolchain\android"
set "ANDROID_SDK_ROOT=E:\miaoban-toolchain\android"
set "JAVA_HOME=C:\Users\Administrator\.jdks\ms-17.0.17"
set "GRADLE_OPTS=-Dorg.gradle.daemon=false -Djava.net.preferIPv4Stack=true -Djava.net.preferIPv6Addresses=false"
set "JAVA_TOOL_OPTIONS=-Djava.net.preferIPv4Stack=true -Djava.net.preferIPv6Addresses=false"
set "PATH=%JAVA_HOME%\bin;C:\Windows\System32;C:\Windows;%PATH%"
set "TOOLS=%~dp0"
if "%TOOLS:~-1%"=="\" set "TOOLS=%TOOLS:~0,-1%"
for %%I in ("%TOOLS%\..\..") do set "PROJECT=%%~fI"
set "BUILD_DRIVE=M:"
subst %BUILD_DRIVE% /d >nul 2>&1
subst %BUILD_DRIVE% "%PROJECT%"
if errorlevel 1 goto :failed
set "APP=%BUILD_DRIVE%\miaoban_app"
set "FLUTTER=E:\miaoban-toolchain\flutter\bin\flutter.bat"
set "SOURCE=%APP%\build\app\outputs\flutter-apk\app-debug.apk"
set "TARGET=%PROJECT%\dist\miaoban-1.0.15-livetalking-debug.apk"
set "LOG=%PROJECT%\dist\build-1.0.15.log"

if not exist "%PROJECT%\dist" mkdir "%PROJECT%\dist"
del /q "%PROJECT%\dist\build-1.0.15.done" 2>nul
del /q "%PROJECT%\dist\build-1.0.15.failed" 2>nul

cd /d "%APP%"
if not exist "E:\miaoban-toolchain\turn-local-secret.txt" goto :failed
set /p TURN_SECRET=<"E:\miaoban-toolchain\turn-local-secret.txt"
call "%FLUTTER%" clean >> "%LOG%" 2>&1
if errorlevel 1 goto :failed
call "%FLUTTER%" build apk --debug --target-platform android-arm64 --dart-define=MIAOBAN_API_URL=http://127.0.0.1:8000 --dart-define=MIAOBAN_ALLOW_USB_FALLBACK=true --dart-define=MIAOBAN_LIVETALKING_URL=http://127.0.0.1:8010 --dart-define=MIAOBAN_LOCAL_TURN_PASSWORD=%TURN_SECRET% > "%LOG%" 2>&1
if errorlevel 1 goto :failed
copy /y "%SOURCE%" "%TARGET%" >> "%LOG%" 2>&1
if errorlevel 1 goto :failed
echo ok>"%PROJECT%\dist\build-1.0.15.done"
subst %BUILD_DRIVE% /d >nul 2>&1
exit /b 0

:failed
echo failed>"%PROJECT%\dist\build-1.0.15.failed"
subst %BUILD_DRIVE% /d >nul 2>&1
exit /b 1
