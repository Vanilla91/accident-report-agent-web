@echo off
chcp 65001 >nul
echo ============================================================
echo   事故调查报告自动生成系统
echo ============================================================
echo.

cd /d "%~dp0"

REM Check for .env
if not exist ".env" (
    echo [警告] .env 文件不存在，请复制 .env.example 为 .env 并配置 API Key
    echo   copy .env.example .env
    echo.
)

REM Check for virtual environment
if exist ".venv\Scripts\python.exe" (
    echo [信息] 使用虚拟环境 .venv
    set PYTHON=.venv\Scripts\python.exe
) else (
    echo [信息] 使用系统 Python
    set PYTHON=python
)

echo [启动] 正在启动 FastAPI + Streamlit...
echo.
echo   FastAPI 后端: http://127.0.0.1:8000
echo   API 文档:     http://127.0.0.1:8000/docs
echo   Streamlit:    http://127.0.0.1:8501
echo.
echo 按 Ctrl+C 停止所有服务
echo.

%PYTHON% run.py
pause
