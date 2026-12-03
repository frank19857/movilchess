@echo off
chcp 65001 >nul
title MovilChess
cd /d "%~dp0"
echo.
echo  Iniciando MovilChess...
echo.
py serve.py --open
if errorlevel 1 pause
