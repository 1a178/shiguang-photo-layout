@echo off
chcp 936 >nul
setlocal
set "APP=%~dp0MemoryLayout.exe"
if not exist "%APP%" (
  echo 启动失败：未找到 MemoryLayout.exe。
  echo 请完整解压便携版，保留 _internal 文件夹。
  pause
  exit /b 1
)
if not exist "%~dp0_internal\" (
  echo 启动失败：缺少 _internal 文件夹。
  echo 请重新完整解压便携版，不要单独复制 EXE。
  pause
  exit /b 1
)
start "" /D "%~dp0" "%APP%" %*
if errorlevel 1 (
  echo 无法启动程序。请运行“启动拾光_调试模式.bat”查看错误日志。
  pause
  exit /b 1
)
exit /b 0
