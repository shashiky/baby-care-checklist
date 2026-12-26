@echo off
title Baby care checklist
cd /d "%~dp0"
set PY=python
where py >nul 2>nul && set PY=py -3
%PY% serve.py
if errorlevel 1 pause
