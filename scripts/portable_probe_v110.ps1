param(
    [string]$ReleaseRoot = (Join-Path (Split-Path $PSScriptRoot -Parent) 'release'),
    [string]$WorkRoot = (Join-Path (Split-Path $PSScriptRoot -Parent) '.runtime-data\v110-portable-probe')
)
$ErrorActionPreference = 'Stop'
$name = '拾光照片拼版工具_v1.1.0_便携版'
$source = Join-Path $ReleaseRoot $name
$zip = Join-Path $ReleaseRoot ($name + '.zip')
$project = Join-Path (Split-Path $PSScriptRoot -Parent) '.runtime-data\v110-gui-acceptance\V1.1.0_GUI验收项目.json'
foreach ($path in @($source, $zip, $project)) {
    if (-not (Test-Path -LiteralPath $path)) { throw "测试输入不存在：$path" }
}
New-Item -ItemType Directory -Path $WorkRoot -Force | Out-Null
$run = Join-Path $WorkRoot ([DateTime]::Now.ToString('yyyyMMdd_HHmmss_fff') + '_中文 空格')
New-Item -ItemType Directory -Path $run | Out-Null
Expand-Archive -LiteralPath $zip -DestinationPath $run
$unzipped = Join-Path $run $name

function Wait-Window([string]$exe, [int[]]$exclude, [int]$seconds = 30) {
    $end = [DateTime]::Now.AddSeconds($seconds)
    while ([DateTime]::Now -lt $end) {
        $p = Get-Process -Name MemoryLayout -ErrorAction SilentlyContinue |
            Where-Object { $_.Path -eq $exe -and $_.Id -notin $exclude -and $_.MainWindowHandle -ne 0 -and
                           $_.MainWindowTitle -like '*V1.1.0*GUI验收项目.json*' } |
            Select-Object -First 1
        if ($p) {
            return $p
        }
        Start-Sleep -Milliseconds 400
    }
    throw "未出现 V1.1.0 主窗口：$exe"
}

function Close-TestWindow($p) {
    if (-not $p) { return }
    try { $null = $p.CloseMainWindow() } catch { }
    Start-Sleep -Seconds 1
    $stillThere = Get-Process -Id $p.Id -ErrorAction SilentlyContinue
    if ($stillThere) { Stop-Process -Id $p.Id -Force }
}

$results = @()
$oldPath = $env:PATH
$oldData = $env:MEMORY_LAYOUT_DATA
try {
    # A clean process PATH deliberately excludes the developer venv and Python installation.
    $env:PATH = "$env:SystemRoot\System32;$env:SystemRoot"
    $env:MEMORY_LAYOUT_DATA = (Join-Path $run '应用数据')
    foreach ($entry in @(@($source, 'EXE'), @($source, 'BAT'), @($unzipped, 'ZIP解压EXE'), @($unzipped, 'ZIP解压BAT'))) {
        $folder = $entry[0]
        $kind = $entry[1]
        $exe = Join-Path $folder 'MemoryLayout.exe'
        if (-not (Test-Path -LiteralPath (Join-Path $folder '_internal'))) { throw "依赖目录缺失：$folder" }
        $p = $null
        try {
            $baseline = @(Get-Process -Name MemoryLayout -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
            if ($kind -like '*BAT') {
                & (Join-Path $folder '启动拾光.bat') $project
                if ($LASTEXITCODE -ne 0) { throw "BAT 返回 $LASTEXITCODE" }
            } else {
                $null = Start-Process -FilePath $exe -ArgumentList ('"' + $project + '"') -WorkingDirectory $folder -PassThru
            }
            $p = Wait-Window $exe $baseline
            $results += [pscustomobject]@{ Mode = $kind; Path = $exe; WindowTitle = $p.MainWindowTitle; Passed = $true }
        } finally {
            Close-TestWindow $p
        }
    }
} finally {
    $env:PATH = $oldPath
    $env:MEMORY_LAYOUT_DATA = $oldData
}
$results | Format-Table -AutoSize | Out-String | Write-Output
Write-Output "ZIP解压测试目录：$run"

