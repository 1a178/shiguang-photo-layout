# 拾光 · 照片拼版工具（MemoryLayout）

当前源码版本：**1.1.0**。面向实体相册制作的 Windows 离线照片拼版工具，支持批量排版、模板编辑与高清冲洗图导出。照片仅在本机处理。

## 普通用户

目前尚无经本仓库源码重新验证的 GitHub Release 下载附件。取得 Windows 便携版后，请**完整解压 ZIP**，保留 `MemoryLayout.exe` 与 `_internal` 在同一目录，双击 `MemoryLayout.exe` 启动；不要单独复制 EXE。

## 开发者

建议 Windows 10/11、Python 3.12。克隆仓库后在仓库根目录运行：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe main.py
.\.venv\Scripts\python.exe -m pytest -q tests
```

准备好本版本的 PDF、DOCX 使用手册后，运行 `一键发布.bat`，脚本会运行测试、使用 `MemoryLayout.spec` 打包，并生成 `release` 下的便携文件夹和 ZIP。打包前应核查手册和附件不包含私人信息。仓库不跟踪 `release`、`dist`、原始照片或项目数据。

## 功能

- 递归导入 JPG、PNG、WEBP、HEIC 等照片，识别 EXIF 方向；原图只读。
- 3–10 寸、A4 和自定义相纸；横向/纵向、DPI、边距与间隙可设；项目中可混用规格。
- 批量自由装箱与固定数量拼版；45 款 1–12 图矩形模板；完整显示或主动填满裁剪。
- 手动调整、交换与替换、撤销恢复；JSON 项目保存与 V1.0.0 项目兼容。
- 按相纸规格分类导出高清 JPG、索引、CSV 和统计。

## 目录

`main.py` 是入口；`memory_layout/` 为程序；`tests/` 为测试；`MemoryLayout.spec` 为 PyInstaller 配置；`scripts/release.py` 和 `一键发布.bat` 为发布入口；`文档/第三方许可证/` 保存第三方声明。版本更新见 `版本更新记录.txt`。

本仓库尚未选择项目自身的开源许可证。公开可见不等于已授予任意再分发或商业使用许可。
