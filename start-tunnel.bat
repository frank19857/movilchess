@echo off
chcp 65001 >nul
title MovilChess - Tunel HTTPS
cd /d "%~dp0"
echo.
echo  Iniciando MovilChess con tunel HTTPS (cloudflared)...
echo  Espera a que aparezca la URL https://... y escanea el QR.
echo.
py serve.py --tunnel --open
if errorlevel 1 pause
