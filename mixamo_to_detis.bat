@echo off
rem Drop a character folder (or a folder of character folders) onto this file.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0mixamo_to_detis.ps1" %*
pause
