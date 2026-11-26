@echo off
REM 唯一的安装入口：Windows 专用
cd /d %~dp0
set PYTHONPATH=%~dp0\src
python -m pip install -r requirements.txt
chcp 936
echo done