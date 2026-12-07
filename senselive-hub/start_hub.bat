@echo off
title SenseLive License and Device Management Hub
cd /d "%~dp0"
echo ==================================================================
echo         SenseLive License and Device Management Hub
echo ==================================================================
echo.
echo Starting SenseLive Hub on http://localhost:5000 ...
echo (Press Ctrl+C in this window to stop the server)
echo.
python app.py
pause
