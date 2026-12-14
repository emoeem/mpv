@echo off
rem mpv-Emo Windows installer launcher. Forwards arguments to install.ps1.
rem Usage: double-click, or run install.bat from a command prompt.
rem Options (-Dir PATH / -Check / -SkipVenv / -All) are passed through.
if "%~1"=="--help-selftest" goto selftest
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
set "RC=%ERRORLEVEL%"
pause
exit /b %RC%
:selftest
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" -HelpSelftest
exit /b %ERRORLEVEL%
