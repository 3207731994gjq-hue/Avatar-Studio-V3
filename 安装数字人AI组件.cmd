@echo off
set "AVATAR_DATA_ROOT=%~dp0"
if exist "%~dp0data-location.txt" set /p AVATAR_DATA_ROOT=<"%~dp0data-location.txt"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0InstallDigitalHumanAI.ps1" -DataRoot "%AVATAR_DATA_ROOT%"
