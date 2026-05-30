@echo off
title StaticPredictor
cd /d "d:\Google Antigravity\StaticPredictor"
:: Wait 1 second to ensure server has started, then open browser
start "" cmd /c "timeout /t 1 >nul && start http://127.0.0.1:8000"
.venv\Scripts\python.exe run.py
