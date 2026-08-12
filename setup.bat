@echo off
chcp 65001 >nul
title Кван Minecraft - Setup
cd /d "%~dp0"

echo ============================================
echo  Установка Кван Minecraft
echo ============================================
echo.

echo [1/2] Python зависимости...
pip install -r requirements.txt

echo.
echo [2/2] Бот (Node.js + mineflayer)...
cd bot
if not exist node_modules (
    npm install
) else (
    echo node_modules уже есть, пропускаю npm install
)
cd ..

echo.
echo Готово! Запускай run.bat
echo.
pause