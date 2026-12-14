@echo off
rem mpv-Emo Windows 安装器入口：转发到 install.ps1
rem 用法：双击本文件，或在命令行执行 install.bat
rem 需要参数时（--Dir / --Check / --SkipVenv / --All）用 PowerShell 直接调 install.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
pause
