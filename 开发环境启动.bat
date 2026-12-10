@echo off
chcp 936 >nul
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo 开发虚拟环境不存在，请先运行 scripts\setup.ps1。
  pause
  exit /b 1
)
".venv\Scripts\python.exe" "main.py" %*
if errorlevel 1 (
  echo 源码启动失败，请检查以上报错。
  pause
  exit /b 1
)
