param([string]$Python = 'python')
$ErrorActionPreference = 'Stop'
$projectDir = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectDir
& $Python -c "import sys; assert sys.version_info >= (3, 11), '需要 Python 3.11 或更新版本'"
if ($LASTEXITCODE -ne 0) { throw 'Python 不可用；请使用 -Python 指定 Python 3.11/3.12 的完整路径。' }
& $Python -m venv .venv
if ($LASTEXITCODE -ne 0) { throw '虚拟环境创建失败。' }
& '.\.venv\Scripts\python.exe' -m pip install -r requirements-dev.txt
if ($LASTEXITCODE -ne 0) { throw '依赖安装失败。请检查网络后重新运行。' }
Write-Host '安装完成。双击 启动拾光.bat 即可运行。之后不需要网络。'
