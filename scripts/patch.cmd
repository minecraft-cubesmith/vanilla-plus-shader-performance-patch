@echo off
rem Runs patch.ps1. You can also drop the original archive of the shader on this file.
setlocal
powershell -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0patch.ps1" %*
set "code=%errorlevel%"
rem Keep the window open after a double click.
setlocal enabledelayedexpansion
if not "!cmdcmdline:%~nx0=!"=="!cmdcmdline!" pause
exit /b %code%
