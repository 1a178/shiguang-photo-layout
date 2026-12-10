@echo off
chcp 936 >nul
setlocal
set "APP=%~dp0MemoryLayoutDebug.exe"
set "LOGDIR=%LOCALAPPDATA%\MemoryLayout\logs"
if not exist "%LOGDIR%" mkdir "%LOGDIR%"
set "LOG=%LOGDIR%\启动调试.log"
echo ==== %date% %time% ==== > "%LOG%"
echo 调试程序：%APP% >> "%LOG%"
if not exist "%APP%" (
  echo 缺少 MemoryLayoutDebug.exe，请完整解压便携版。 >> "%LOG%"
  goto failed
)
if not exist "%~dp0_internal\" (
  echo 缺少 _internal 文件夹，请完整解压便携版。 >> "%LOG%"
  goto failed
)
echo 正在启动拾光。关闭程序后，本窗口将显示结果。
"%APP%" %* >> "%LOG%" 2>&1
set "CODE=%ERRORLEVEL%"
echo 退出代码：%CODE% >> "%LOG%"
if not "%CODE%"=="0" goto failed
echo 程序已正常关闭。调试日志：%LOG%
echo 应用日志：%LOCALAPPDATA%\MemoryLayout\memory-layout.log
pause
exit /b 0
:failed
echo 启动失败。调试日志：%LOG%
echo 应用日志：%LOCALAPPDATA%\MemoryLayout\memory-layout.log
type "%LOG%"
pause
exit /b 1
