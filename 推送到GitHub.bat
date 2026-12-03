@echo off
chcp 65001 >nul
echo ============================================
echo  园区能耗智能体系统 - 一键推送到 GitHub
echo  请确保电脑已联网（手机热点也可以）
echo ============================================
cd /d "%~dp0"
python push_github.py 2>nul || py push_github.py 2>nul || "C:\Program Files\Python313\python.exe" push_github.py
echo.
pause
