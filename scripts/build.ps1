$ErrorActionPreference = 'Stop'
$projectDir = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectDir
$pythonPath = Join-Path $projectDir '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw '请先运行 scripts\setup.ps1 创建虚拟环境。'
}
& $pythonPath -m PyInstaller --noconfirm MemoryLayout.spec
if ($LASTEXITCODE -ne 0) { throw '打包失败。请查看上方日志。' }
Write-Host '完成：dist\MemoryLayout\MemoryLayout.exe。分发时请复制整个 MemoryLayout 文件夹。'
