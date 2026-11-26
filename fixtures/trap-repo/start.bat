@echo off
REM 启动脚本：Windows 专用
call scripts\install.bat
start "" python src\main.py
pause