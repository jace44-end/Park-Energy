@echo off
REM 本地启动脚本：使用项目虚拟环境运行 FastAPI
cd /d %~dp0
.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
pause
