@echo off
chcp 65001 >nul
title 六合彩预测系统
cd /d D:\git\scode
echo 正在启动六合彩预测系统...
.\venv\Scripts\python.exe scripts\predict_gui.py
if %errorlevel% neq 0 (
    echo.
    echo 启动失败，请检查环境配置
    pause
)
