@echo off
rem SPDX-FileCopyrightText: 2026 Apostolos Bouzalas
rem SPDX-License-Identifier: MIT
rem Drop a character folder (or a folder of character folders) onto this file.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts/mixamo_to_detis.ps1" %*
pause
