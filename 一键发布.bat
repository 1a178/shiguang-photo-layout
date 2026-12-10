@echo off
chcp 936 >nul
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo 缺少开发虚拟环境，无法进行测试和打包。
  pause
  exit /b 1
)
".venv\Scripts\python.exe" "scripts\release.py"
if errorlevel 1 (
  echo 发布失败，已有可用版本未覆盖。
  pause
  exit /b 1
)
echo 发布完成。
pause
