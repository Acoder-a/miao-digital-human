@echo off
setlocal
set "SystemRoot=C:\Windows"
set "WINDIR=C:\Windows"
set "ComSpec=C:\Windows\System32\cmd.exe"
set "PATH=C:\Windows\System32;C:\Windows;%PATH%"
set "ADB=E:\miaoban-toolchain\android\platform-tools\adb.exe"
set "LOG=%~dp0..\..\dist\adb-diagnostic.log"
"%ADB%" -P 5038 nodaemon server > "%LOG%" 2>&1
exit /b %errorlevel%
