$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$source = Join-Path $root '文档\拾光照片拼版工具V1.1.0用户使用手册.docx'
$target = Join-Path $root '文档\拾光照片拼版工具V1.1.0用户使用手册.pdf'
$word = New-Object -ComObject KWPS.Application
$word.Visible = $false
$word.DisplayAlerts = 0
try {
    $document = $word.Documents.Open($source, $false, $true)
    try { $document.ExportAsFixedFormat($target, 17) }
    finally { $document.Close($false) }
}
finally { $word.Quit() }
if (-not (Test-Path -LiteralPath $target)) { throw 'PDF 未生成' }
Write-Output $target

