@echo off
rem mpv-Emo Windows file association helper. Forwards args to associate.ps1.
rem Usage: double-click to register; run with -Uninstall to remove.
if "%~1"=="--help-selftest" goto selftest
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0associate.ps1" %*
set "RC=%ERRORLEVEL%"
pause
exit /b %RC%
:selftest
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0associate.ps1" -HelpSelftest
exit /b %ERRORLEVEL%
